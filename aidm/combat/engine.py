"""AIDM-DES-001.2 deterministic prototype combat controller, no LLM/DB.

COSTA implementation against BON AIDM-CMB-SEQ-001 §§7-14 WORKING DESIGN:
formal design/UAT and ALEK Sprint rebaseline remain independent gates.
Supported: owner-configured 2-side, level-1/HD1 stationary melee fixture.
All other phases are logged truthfully disabled or blocked, never faked.
"""
from __future__ import annotations
from aidm.turn_trace import traced

from aidm.character_identity import pronouns

from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from enum import Enum
import json
from pathlib import Path
import re
from textwrap import shorten
from threading import RLock
from types import MappingProxyType
from typing import Any, Callable, Mapping

from aidm.geometry import SpatialError

from .calculation import HAPPENED, in_words, modifier, saving_throw
from .dice import (Die, DiceRoller, RawDieResult, FixedRollsExhausted,
                   FixedRollOutOfRange, InvalidRollSource)
from .conditions import ConditionStateService
from .modifiers import ModifierContext, ModifierDecision, ModifierError, validate_modifier_decision
from .modifier_lifecycle import ModifierLedger, ModifierPlan
from .condition_runtime import CombatClockRuntime, CombatConditionRuntime
from .morale import (
    MoraleActor, MoraleError, MoraleProcessor, MoraleSubject, MoraleSubjectType,
    format_morale_roll,
)
from .rules_reference import (
    FLAIL_RULE, ModifierContribution, PrototypeReferenceProvider,
    ReferenceProvider, RuleProfile, UnsupportedRule, resolve_wielded_weapon, effective_ability_score,
)
from .state import Combatant, Controller, EncounterDefinition, FixtureDefinition, Origin
from .initiative import (AttackIntent, InitiativeLane, acts_in, melee_intent, schedule_attack_phase, validate_shield,
                         DELAY_RULE, MAGIC_ACTIONS, NO_WEAPON, SHIELD_REFS)
from .magic_phase import MagicPhase
from .missile import MissileScene, missile_intent, declared_actor, dexterity, shot_facts, SOURCE


class CombatError(ValueError):
    """Non-mutating unsafe/invalid combat request; never leaks private details."""


class WeaponSwitchRefusal(CombatError):
    """Player-safe, deterministic equipment refusal after actor/item authority is established."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class CombatStatus(str, Enum):
    READY = "READY"
    NEEDS_PLAYER_INPUT = "NEEDS_PLAYER_INPUT"
    NEEDS_AGENT_INPUT = "NEEDS_AGENT_INPUT"
    NEEDS_RULING = "NEEDS_RULING"
    TERMINAL = "TERMINAL"


class SurpriseKind(str, Enum):
    NONE = "NONE"
    SURPRISING_SIDE = "SURPRISING_SIDE"


class Phase(str, Enum):
    PRE_INITIATIVE = "PRE_INITIATIVE"
    INITIATIVE = "INITIATIVE"
    MORALE = "MONSTER_NPC_MORALE"
    MOVEMENT = "MOVEMENT"
    MISSILE = "MISSILE"
    MAGIC = "MAGIC"
    MELEE = "MELEE"
    DM_END = "DM_SPECIAL_END"


@dataclass(frozen=True, slots=True)
class SurpriseResult:
    kind: SurpriseKind
    encounter_id: str
    resolved_by: str
    source_event_id: str
    rules_profile_ref: str
    surprising_side_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, SurpriseKind) or self.resolved_by != "ENCOUNTER_AGENT":
            raise CombatError("Trusted, resolved Encounter Agent surprise result required")
        if not all(isinstance(x, str) and x.strip() for x in
                   (self.encounter_id, self.source_event_id, self.rules_profile_ref)):
            raise CombatError("Missing surprise provenance")
        if (self.kind is SurpriseKind.NONE and self.surprising_side_id is not None) or (self.kind is SurpriseKind.SURPRISING_SIDE and not self.surprising_side_id):
            raise CombatError("Contradictory surprise result")


@dataclass(frozen=True, slots=True)
class DiceKit:
    """Explicit selected dice, copied into immutable fixture mappings."""
    initiative: Mapping[str, Die]
    attack: Mapping[str, Die]
    damage: Mapping[str, Die]
    morale: tuple[Die, Die] | None = None

    def __post_init__(self) -> None:
        for field in ("initiative", "attack", "damage"):
            selected = getattr(self, field)
            if not isinstance(selected, Mapping) or any(
                not isinstance(key, str) or not isinstance(die, Die)
                for key, die in selected.items()
            ):
                raise CombatError("Dice kit requires explicit selected Die objects")
            object.__setattr__(self, field, MappingProxyType(dict(selected)))
        if self.morale is not None and (
                type(self.morale) is not tuple or len(self.morale) != 2
                or any(not isinstance(d, Die) or d.sides != 6 for d in self.morale)):
            raise CombatError("Morale requires exactly two explicitly selected d6")


@dataclass(frozen=True, slots=True)
class Decision:
    session_id: str
    encounter_id: str
    actor_id: str
    side_id: str
    round_index: int
    version: int
    token: str
    allowed_targets: tuple[str, ...]
    status: CombatStatus
    # DES-004.3.11: set only when the engine itself resolved the target at the
    # attack checkpoint (an autonomous substitution or a player's replacement
    # choice). None means the caller applies the ordinary declared/nearest rule.
    resolved_target_id: str | None = None


@dataclass(frozen=True, slots=True)
class ReplacementRequest:
    """Pending player decision (DES-004.3.11), never a model proposal.

    The declared target of a player character became unavailable at the attack
    checkpoint and at least one eligible alternative exists for the SAME
    declared attack and weapon. ``candidates`` is nearest-first, equal distances
    in encounter order. Nothing here moves anyone or rolls anything.
    """
    session_id: str
    encounter_id: str
    actor_id: str
    side_id: str
    round_index: int
    version: int
    token: str
    phase: str
    original_target_id: str
    reason: str
    candidates: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class CombatCommand:
    command_id: str
    session_id: str
    actor_id: str
    expected_version: int
    decision_token: str
    kind: str
    target_id: str | None = None
    modifier_decision: ModifierDecision | None = None
    original_player_text: str = ""
    correlation_id: str | None = None


@dataclass(frozen=True, slots=True)
class CombatEvent:
    seq: int
    encounter_id: str
    session_id: str
    round_index: int
    phase: str
    kind: str
    side_id: str | None
    actor_id: str | None
    state_version_before: int
    state_version_after: int
    details: dict[str, Any]
    public_message: str | None


STEP_AWAY_FEET = 10            # so near, from centre to centre, that the players wonder why it does not strike
AUTHORED_CONTACT_FEET = 5      # legacy authored relations only; computed scenes decide contact by geometry


@dataclass(frozen=True, slots=True)
class AttackRefusal:
    """Why a combatant cannot use a weapon it has right now: a stable code and one plain sentence for its own side."""
    code: str
    text: str


def shield_hands(provider, actor) -> int:
    """One hand when the combatant has a shield equipped, else none (a shield is held, worn armour is not)."""
    is_shield = getattr(provider, "is_shield", None) or SHIELD_REFS.__contains__
    return 1 if any(is_shield(item.item_ref) for item in actor.equipped_items) else 0


def equipment_hands(provider, profile, actor, wielded_ref, assumed=None) -> int | None:
    """Hands taken by the wielded weapon and an equipped shield; None when they cannot be established.

    The one arithmetic behind the hands rule (DES-018.2.3). The engine applies it to every declared attack and every
    light command, and the reviewed lighting scenes use it to place a light only in a hand that is really free.
    `assumed` is the lighting scene's reviewed {weapon ref: hands} for a weapon whose rules leave the hands
    unestablished (a HOUSE_ASSUMPTION); an established value always wins.
    """
    hands = 0
    if wielded_ref is not None:
        try:
            weapon = provider.weapon(wielded_ref, profile)
        except UnsupportedRule:
            return None
        taken = weapon.hands_required if weapon.hands_required in (1, 2) else (assumed or {}).get(wielded_ref)
        if taken not in (1, 2):
            return None
        hands += taken
    return hands + shield_hands(provider, actor)


class CombatEngine(MagicPhase):
    """Single in-memory working state, synchronous test-harness command boundary.

    Not a replacement for the future authoritative Bookkeeper. Caller is a
    trusted orchestrator, not an untrusted direct HTTP/player write endpoint.
    The owner accepted separate permanent event/Bookkeeper implementations.
    """

    def _is_dead(self, actor_id):
        return self._hp[actor_id]<=0 or bool(self._condition_state and self._condition_state.named(actor_id, "DEAD"))

    def _melee_eligible(self, actor_id: str, target_id: str) -> bool:
        """Contact AND sight: an attacker cannot strike what it cannot see (DES-018.2.3)."""
        return (self._melee_contact(actor_id, target_id) and self._observer_sees(actor_id, target_id)
                and self.effect_denial(actor_id, "ATTACK_MELEE", target_id) is None)

    def _melee_contact(self, actor_id: str, target_id: str) -> bool:
        """Geometric melee contact with line of sight; the pre-illumination eligibility, unchanged."""
        if self._is_dead(actor_id) or self._is_dead(target_id):
            return False
        try:
            if self.definition.battleground.computed_scene is not None:
                fact = self.spatial_provider.get_facts(actor_id, target_id)
                return fact.melee_eligible is True and fact.has_line_of_sight is True
            return self.spatial_provider.get_relation(actor_id, target_id).melee_eligible
        except SpatialError:
            return False

    # ------------------------------------------------------------------------------------------------------------
    # DES-006.3 active effects. The effect desk (aidm.bookkeeper.effects) holds each effect with its own rule text and
    # answers what follows from it; the engine asks at its existing checkpoints and never judges an effect by its name.
    # Without a desk, or with no active effect, every helper answers "nothing changes" and no journal entry is added.
    # ------------------------------------------------------------------------------------------------------------
    def _init_effects(self, effects) -> None:
        from aidm.bookkeeper.effects import EffectDesk, EffectWorld
        if not isinstance(effects, EffectDesk) or effects.runtime is not self.condition_runtime:
            raise CombatError("The effect desk must share this combat's condition runtime")

        def within(where, radius_ft):
            query = getattr(self.spatial_provider, "within", None)
            if query is None:
                raise UnsupportedRule("Area effects need computed positions")
            return query(where, radius_ft)

        def place(where):
            if isinstance(where, str):
                if where not in {n.entity_id for n in self.spatial_provider.snapshot().nodes}:
                    raise UnsupportedRule("That entity is not in the scene")
            else:
                try:
                    within(where, 1)
                except SpatialError as exc:
                    raise UnsupportedRule(str(exc)) from None
        effects.attach(EffectWorld(
            {a.encounter_actor_id: a.side_id for a in self.definition.members},
            lambda ident: not self._is_dead(ident) and not (self._morale and ident in self._morale.escaped_actor_ids),
            within, place, lambda: dict(self.lighting_environment_facts())), bookkeeper=self._bookkeeper)
        self.effects = effects

    # ---- who fights whom (AIDM-DES-001.4.2). A combatant's side is a record that never changes during a battle. While it is
    # under the influence of somebody of another side it acts for that one, as an NPC companion does (owner's ruling, 30 Dec
    # 2026): it may fight its former allies, not its friend's companions, and shares its friend's initiative. All of it ends
    # with the effect. The Bookkeeper owns the effect; the creature's own planner decides what it does.
    def influence_on(self, actor_id: str):
        """The effect by which somebody of another side may ask things of this autonomous combatant now, or None."""
        actor = self._actors[actor_id]
        if self.effects is None or actor.controller is not Controller.AGENT:
            return None
        return next((i for i in self.effects.influences(actor_id) if self._actors[i.source_id].side_id != actor.side_id), None)

    def _clashed(self, actor_id: str, held) -> set[str]:
        """Everybody with whom this combatant has exchanged an attack, hit or miss, since that influence began."""
        return self._clashes.get(held.effect_id, set())

    def has_turned(self, actor_id: str) -> bool:
        """Under an influence that still holds it has attacked one of its own side."""
        held, side = self.influence_on(actor_id), self._actors[actor_id].side_id
        return held is not None and any(self._actors[a].side_id == side for a in self._clashed(actor_id, held))

    def opposed(self, one: str, other: str) -> bool:
        """These two are on different sides, or one of them has turned on the side they share."""
        return one != other and (self._actors[one].side_id != self._actors[other].side_id
                                 or self.has_turned(one) or self.has_turned(other))

    def acts_for(self, actor_id: str) -> str:
        """The side this combatant acts with now: its own, or its friend's while an influence holds."""
        held = self.influence_on(actor_id)
        return self._actors[actor_id if held is None else held.source_id].side_id

    def at_peace(self, one: str, other: str) -> bool:
        """One of the two is an influenced creature, the other its friend, one of his companions or another creature won over
        for them, and neither has attacked the other since: it fights them only when they attack it (PM p39)."""
        for creature, near in ((one, other), (other, one)):
            held = self.influence_on(creature)
            if held is not None and self._actors[held.source_id].side_id == self.acts_for(near):
                return near not in self._clashed(creature, held)
        return False

    def may_fight(self, actor_id: str, target_id: str) -> bool:
        """May this combatant choose that one as a target? Range, sight and what its effects forbid are checked elsewhere."""
        if self.influence_on(actor_id) is not None:
            return actor_id != target_id and not self.at_peace(actor_id, target_id)
        return self.opposed(actor_id, target_id)

    def fighting(self, one: str, other: str) -> bool:
        """Is contact between these two melee?"""
        return self.opposed(one, other) and not self.at_peace(one, other)

    def _may_strike_now(self, actor_id: str, target_id: str) -> bool:
        """At the attack itself a former ally, or a creature that is with us, is only ever struck when it was named."""
        return (self._actors[actor_id].side_id != self._actors[target_id].side_id and not self.at_peace(actor_id, target_id)
                or self._accepted_targets.get(actor_id) == target_id and self.may_fight(actor_id, target_id))

    def instruct_creature(self, *, commander_actor_id: str, creature_actor_id: str, operation: str, words: str,
                          text: str | None = None, concerns: tuple[str, ...] = (), answer: str = "") -> None:
        """What the one who influences a creature asked of it, and whether it agreed: SET, CLEAR or REFUSED.

        The same trusted boundary as set_standing_orders: at the declaration, without an action, a die or time. The
        Bookkeeper keeps an agreed instruction with the effect. The creature's own planner decides later how to follow it.
        `concerns` are the others whom the instruction names: a mention of the creature that carries it out says nothing new.
        """
        from aidm.bookkeeper.effects import Instruction
        with self._lock:
            commander, creature = self._actors.get(commander_actor_id), self._actors.get(creature_actor_id)
            influence = None if creature is None else self.influence_on(creature_actor_id)
            if (not self.awaiting_round_declaration() or commander is None or influence is None
                    or influence.source_id != commander_actor_id or commander.side_id != self._party
                    or commander.controller is not Controller.HUMAN or commander.origin is not Origin.CHARACTER
                    or not self._player_visible(creature)
                    or not self.can_declare(commander_actor_id) or not self.can_declare(creature_actor_id)):
                raise CombatError("This character cannot ask anything of that creature now")
            if (operation not in ("SET", "CLEAR", "REFUSED") or not isinstance(words, str) or not words.strip()
                    or (operation == "SET") != (text is not None) or (concerns and text is None)
                    or text is not None and (not text.strip() or len(text) > 1000)
                    or not set(concerns) <= set(self._actors)):
                raise CombatError("Invalid instruction")
            concerns = tuple(a for a in concerns if a != creature_actor_id)
            if operation != "REFUSED":
                self.effects.instruct(influence.effect_id, None if text is None else
                                      Instruction(words.strip(), text.strip(), concerns),
                                      f"{self.definition.encounter_id}:instruction:{len(self._events)}")
            self._append(Phase.PRE_INITIATIVE, "CREATURE_INSTRUCTED", commander.side_id, commander_actor_id,
                         {"creature_id": creature_actor_id, "effect_id": influence.effect_id, "label": influence.label,
                          "operation": operation, "words": words.strip(), "instruction": text, "concerns": list(concerns),
                          "private_answer": answer, "consumed_action": False, "player_visible": False})

    def effect_denial(self, actor_id: str, action: str, other_id: str | None = None):
        """Why an active effect prevents this action now (a Denial), or None. CAST is answered for the casting build."""
        return None if self.effects is None else self.effects.denial(actor_id, action, other_id)

    def _incapacitated_by_effect(self, actor_id: str) -> bool:
        denied = self.effect_denial(actor_id, "HOLD")      # no rule names HOLD: only "no action at all" matches
        return denied is not None

    def defence_against(self, target: Combatant, attacker_id: str | None, attack: str):
        """Armour class for one incoming attack: the better of the normal value and what an effect gives. Never stored."""
        ac, entries = self.provider.effective_ac(target, self.profile)
        given = None if self.effects is None else self.effects.armour_class(target.encounter_actor_id, attacker_id, attack)
        if given is None or given[0] >= ac:
            return ac, entries
        value, why = given
        return value, (*entries, ModifierContribution(why.source_ref, "ARMOR_CLASS", value - ac,
                                                      f"ActiveEffect:{why.effect_id}"))

    def _attack_adjustments(self, attacker_id: str, target_id: str, attack: str):
        return () if self.effects is None else self.effects.adjustments(attacker_id, target_id, attack)

    # ---- where a number comes from, for the journal (aidm.combat.calculation writes it out) --------------------------------
    def _from_effects(self, adjusted, roll: str) -> list[dict]:
        return [modifier(a.amount, self.effects.name_of(a.effect_id), known=a.effect_id in self._effects_told)
                for a in adjusted if a.roll == roll]

    def _armour_parts(self, actor: Combatant, entries) -> list[dict]:
        """The rows of a derived armour class with their names, the base first. Empty when the record gives the final value."""
        if actor.armor_class_source is not None:
            return []
        equipment = {i.item_ref: i.label for i in actor.equipped_items
                     if self.profile.fixture_loadout_confirmed or i.verification.startswith("OWNER_APPROVED")}
        parts = []
        for index, entry in enumerate(entries):
            label = equipment.get(entry.source_id, "Recorded AC contribution")
            if entry.rule_id.startswith("AbilityModifier:") and entry.operation == "ARMOR_CLASS":
                label = "Dexterity adjustment"
            elif entry.rule_id.endswith(":MAGIC"):
                label += " (magic)"
            elif entry.source_id.endswith(":enchanted"):
                label = equipment.get(entry.source_id.removesuffix(":enchanted"), label) + " (magic)"
            parts.append({"label": label, "amount": entry.amount, "kind": "base" if index == 0 else "adjustment"})
        return parts

    def _armour_record(self, target: Combatant, value: int, entries) -> dict:
        """The armour class that one attack met: its value, what gives it, and what it is without that."""
        effect = next((e.rule_id.partition(":")[2] for e in entries if e.rule_id.startswith("ActiveEffect:")), None)
        if effect is not None:
            return {"value": value, "normal": value - entries[-1].amount, "source": self.effects.name_of(effect),
                    "known": effect in self._effects_told}
        parts = self._armour_parts(target, entries)
        return {"value": value, "normal": value, "known": False, "source": ", ".join(
            f"{p['label']} {p['amount']}" if p["kind"] == "base" else f"{p['label']} {p['amount']:+d}".replace("-", "−")
            for p in parts) or "normal"}

    def armour_class_in_effect(self, actor_id: str) -> list[dict]:
        """What effects make of this combatant's armour class now, by the kind of attack. Empty when they change nothing."""
        target, found = self._actors[actor_id], []
        for attack, against in (("ATTACK_MELEE", "hand-to-hand attacks"), ("ATTACK_MISSILE", "missiles")):
            value, entries = self.defence_against(target, None, attack)
            if entries[-1].rule_id.startswith("ActiveEffect:"):
                found.append({"source": self._armour_record(target, value, entries)["source"], "against": against, "value": value})
        return found

    # ---- what an effect keeps somebody from, in words the players may read ---------------------------------------------------
    def _guard(self, denied) -> str:
        """The effect that prevents it, by name when the players were told of it."""
        return self.effects.name_of(denied.effect_id) if denied.effect_id in self._effects_told else "something unseen"

    def _own_state(self, denied) -> str:
        """' (blinded)': the combatant's own state that prevents it, when the players were told of that; otherwise nothing."""
        return f" ({in_words(denied.label).lower()})" if denied is not None and denied.effect_id in self._effects_told else ""

    def _kept_from(self, actor_id: str, guarded, action: str = "ATTACK_MELEE") -> str:
        """'Living statue 1 is kept from striking Ralt by Protection from Evil'."""
        names = [self._actors[t].display_name for t, _ in guarded]
        whom = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        by = " and ".join(dict.fromkeys(self._guard(d) for _, d in guarded))
        return (f"{self._actors[actor_id].display_name} is kept from {'striking' if action == 'ATTACK_MELEE' else 'shooting at'} "
                f"{whom} by {by}")

    def guarded_text(self, actor_id: str, target_id: str, action: str) -> str | None:
        """The same sentence when an effect is what keeps this one from attacking that one now; otherwise None."""
        denied = self.effect_denial(actor_id, action, target_id)
        return None if denied is None else self._kept_from(actor_id, [(target_id, denied)], action)

    def _held_off_from(self, actor_id: str) -> list[tuple[str, Any]]:
        """Opponents whom an effect keeps this combatant from striking: in its reach, or no more than a step away.

        Empty for somebody who cannot strike at all, or who has an opponent before him that he can strike.
        """
        if self.effects is None or self.effect_denial(actor_id, "ATTACK_MELEE") is not None:
            return []
        fled, rows = self._morale.escaped_actor_ids if self._morale else (), []
        for t in (a.encounter_actor_id for a in self.definition.members):
            if self.fighting(actor_id, t) and not self._is_dead(t) and t not in fled and self._player_visible(self._actors[t]):
                try:
                    distance = self.spatial_provider.get_facts(actor_id, t).distance_ft
                except SpatialError:
                    return []
                rows.append((t, distance, self._melee_contact(actor_id, t), self.effect_denial(actor_id, "ATTACK_MELEE", t)))
        if any(touching and denied is None for _, _, touching, denied in rows):
            return []
        return [(t, denied) for t, distance, touching, denied in rows
                if denied is not None and (touching or distance <= STEP_AWAY_FEET)]

    def point_facts(self, observer_id: str, point) -> dict[str, Any]:
        """Distance, line of sight and visibility from a combatant to an entity or a bare point. Changes nothing.

        A bare point can be seen only in light or daylight: infravision shows warm creatures, not places.
        """
        with self._lock:
            distance, clear = self.spatial_provider.point_facts(observer_id, point)
            visible = clear is True and self._can_observe(observer_id)
            if visible and self._lighting is not None:
                visible = (self._observer_sees(observer_id, point) if isinstance(point, str) and point in self._actors
                           else self._lighting_model().field.at(
                               self._light_positions()[point] if isinstance(point, str) else point).lit)
            return {"distance_ft": distance, "line_of_sight": clear, "visible": visible,
                    "graph_snapshot_version": self.spatial_provider.snapshot().graph_snapshot_version}

    def area_members(self, centre, radius_ft: float) -> tuple[str, ...]:
        """Everyone within the radius, seen or not. For the referee side only: never show it to a player as is."""
        with self._lock:
            return self.spatial_provider.within(centre, radius_ft)

    def _commit_effects(self, change) -> tuple:
        """Run one trusted change and bring everything that depends on it up to date in the same step."""
        with self._lock:
            if self.effects is None:
                raise UnsupportedRule("This combat does not administer effects")
            if self._outcome or self._blocked_reason:
                raise CombatError("Combat is terminal or paused")
            changes = change()
            self._settle_effects()
            self._journal_effects(changes)
            return changes

    def _settle_effects(self) -> None:
        """Follow the GameClock. Effects that ended while time passed outside a combat event are journaled here, once."""
        if self.effects is None:
            return
        self.effects.reconcile()
        fresh = self.effects.expiries_since(self._effect_expiry_cursor)
        self._effect_expiry_cursor += len(fresh)
        self._journal_effects(fresh)

    def _journal_effects(self, changes) -> None:
        fresh = [c for c in changes if c not in self._effect_changes_seen]
        if not fresh:
            return
        self._effect_changes_seen.extend(fresh)
        before = self._version
        self._version += 1
        for c in fresh:
            actor = self._actors.get(c.subject_id)
            shown = actor is not None and self._player_visible(actor)
            text = None
            if shown and c.kind in ("APPLIED", "ENDED", "EXPIRED"):
                text = f"{actor.display_name}: {in_words(c.label)} " + ("takes effect" if c.kind == "APPLIED" else "ends")
            if shown and c.kind == "APPLIED":
                self._effects_told.add(c.effect_id)
            if shown and c.kind == "PASSAGE_SUSPENDED" and c.effect_id in self._effects_told:
                # The players know the effect, so they may read the sentence of its rule that has just been applied.
                text = (f"{actor.display_name} {HAPPENED.get(c.reason, 'changes something')}, and part of "
                        f"{self.effects.name_of(c.effect_id)} ends: “{shorten(c.because.rstrip('.'), 600, placeholder=' …')}”")
            self._append(self._active_phase, "EFFECT_" + c.kind, actor.side_id if actor else None,
                         c.subject_id if actor else None,
                         {"effect_id": c.effect_id, "subject_id": c.subject_id, "label": c.label, "reason": c.reason,
                          "game_seconds": c.game_seconds, "remaining_uses": c.remaining_uses, "because": c.because,
                          "player_visible": shown}, text, before=before)
        if self._pending is not None:
            # The decision on offer was computed before this change: offer the same combatant a fresh one.
            self._pending = None
            self._queue_index -= 1

    def apply_effect(self, proposals, event_id: str) -> tuple:
        """Trusted boundary (never a model or browser value): apply one effect, or several as one step."""
        return self._commit_effects(lambda: self.effects.apply(proposals, event_id))

    def end_effect(self, effect_id: str, reason: str, event_id: str) -> tuple:
        return self._commit_effects(lambda: self.effects.end(effect_id, reason, event_id))

    def spend_effect_use(self, effect_id: str, quantity: int, event_id: str) -> tuple:
        return self._commit_effects(lambda: self.effects.spend_use(effect_id, quantity, event_id))

    def record_effect_check(self, effect_id: str, due_at: int, succeeded: bool, event_id: str, **later) -> tuple:
        return self._commit_effects(lambda: self.effects.record_check(effect_id, due_at, succeeded, event_id, **later))

    def _effects_react(self, reactions, event_id: str) -> None:
        """Tell the desk what just happened, after it is committed. A failure pauses; it never undoes the event."""
        if self.effects is None or self._blocked_reason:
            return
        try:
            for event, actor_id, other_id, attack in reactions:
                if event == "ATTACKS":                  # noted first: the same attack can end the influence
                    for creature, other in ((actor_id, other_id), (other_id, actor_id)):
                        if (held := self.influence_on(creature)) is not None:
                            self._clashes.setdefault(held.effect_id, set()).add(other)
                self._journal_effects(self.effects.react(event, actor_id, other_id, event_id, attack=attack))
        except (UnsupportedRule, SpatialError):
            self._effect_failure()

    def _effects_after_attack(self, event: CombatEvent) -> None:
        if self.effects is None:
            return
        attacker, target = event.actor_id, event.details["target_id"]
        attack = "ATTACK_MISSILE" if event.kind == "MISSILE_RESOLVED" else "ATTACK_MELEE"
        rows = [("ATTACKS", attacker, target, attack), ("IS_ATTACKED", target, attacker, attack)]
        if event.details["hit"]:
            rows.append(("IS_HIT", target, attacker, attack))
        if event.details["damage"] > 0:
            rows.append(("IS_DAMAGED", target, attacker, attack))
        if event.details["hp_before"] > 0 and event.details["hp_after"] == 0:
            rows.append(("FALLS", target, attacker, attack))
        self._effects_react(rows, f"{self.definition.encounter_id}:event:{event.seq}")

    def _effect_failure(self) -> None:
        self._blocked_reason = "An active effect needs a ruling"
        self._append(self._active_phase, "EFFECT_ADMINISTRATION_BLOCKED", None, None, {"player_visible": False})

    def _refresh_effects(self) -> bool:
        """At a checkpoint: read again only an effect whose declared dependencies changed. Normally does nothing."""
        if self.effects is None:
            return True
        try:
            self.effects.refresh()
            return True
        except UnsupportedRule:
            self._effect_failure()
            return False

    def retry_effects(self) -> bool:
        """After a paused interpretation: try once more. Committed results stand either way."""
        with self._lock:
            if self._blocked_reason != "An active effect needs a ruling":
                return False
            self._blocked_reason = None
            return self._refresh_effects()

    # ------------------------------------------------------------------------------------------------------------
    # DES-018.2.3 illumination and visibility.
    # SQL owns the lighting definitions, the Bookkeeper owns every light source, fuel and the game-mode rules for
    # handling them, the GameClock owns elapsed time and Geometry owns who can see what. The engine only ASKS them,
    # at its existing declaration and execution checkpoints; it never decides visibility itself and it never mutates
    # light state: it supplies the combat facts only it knows (positions, equipment hands, round and boundary) and
    # calls the Bookkeeper. An engine built without a lighting setup behaves exactly as before: every helper below
    # answers "visible" when no lighting is modelled.
    # ------------------------------------------------------------------------------------------------------------
    def _init_lighting(self, lighting) -> None:
        """Join the expedition's Bookkeeper (or open a private one from a reviewed setup) and begin this combat in it."""
        from aidm.bookkeeper.service import Bookkeeper, CombatLighting
        from aidm.illumination.runtime import LightingSetup
        if isinstance(lighting, LightingSetup):
            shared, scene, reference = None, lighting.scene, lighting.reference
        elif isinstance(lighting, CombatLighting):
            shared, scene, reference = lighting.bookkeeper, lighting.scene, lighting.bookkeeper.runtime.reference
        else:
            raise CombatError("Typed lighting setup required")
        self._weapon_hands_assumed = dict(scene.weapon_hands_assumed) if scene is not None else {}
        if self.definition.battleground.computed_scene is None:
            raise CombatError("Illumination requires computed spatial facts")
        if self.clock_runtime is None:
            raise CombatError("Illumination requires the GameClock composition")
        clock = self.clock_runtime.clock
        try:
            reference.check_clock(clock.profile.dungeon_turn_seconds)
            nodes = {n.entity_id for n in self.spatial_provider.snapshot().nodes}
            for seed in (scene.sources if scene is not None else ()):
                if seed.holder_id is not None and seed.holder_id not in self._actors:
                    raise ValueError("Light holder is not an encounter actor")
                if seed.anchor_id is not None and seed.anchor_id not in nodes:
                    raise ValueError("Light anchor is not in the spatial graph")
                bounds = self.definition.battleground.computed_scene
                if seed.position is not None and not all(
                        lo <= v <= hi for lo, v, hi in zip(bounds.lower, seed.position, bounds.upper)):
                    raise ValueError("Light position is outside the authored bounds")
            sides = {a.encounter_actor_id: a.side_id for a in self.definition.members}
            bookkeeper = shared if shared is not None else Bookkeeper.open(
                lighting, clock=clock, actor_sides=sides, party_side=self._party)
            if bookkeeper.clock is not clock:
                raise ValueError("The Bookkeeper and the combat must share one GameClock")
            bookkeeper.begin_combat(
                self.definition.encounter_id, sides=sides, scene=scene,
                equipment_hands={a.encounter_actor_id: self._equipment_hands(a) for a in self.definition.members},
                positions=self._light_positions())
        except ValueError as exc:  # LightingError, LightingReferenceError and BookkeeperError are ValueErrors
            raise CombatError(f"Invalid lighting setup: {exc}") from None
        runtime = bookkeeper.runtime
        self._bookkeeper = bookkeeper
        # Arrows and daggers spent earlier in this expedition stay spent; only what is new to it is added.
        party = {a.encounter_actor_id for a in self.definition.party.members}
        carried = bookkeeper.munitions()
        self._ammo = {k: carried.get(k, n) if k[0] in party else n for k, n in self._ammo.items()}
        self._report_munitions()
        self._lighting = runtime
        self._expiry_cursor = bookkeeper.expiry_cursor
        shown = scene if scene is not None else runtime.scene
        self._lighting_scene = shown
        self._append(Phase.PRE_INITIATIVE, "ILLUMINATION_ENABLED", None, None,
                     {"scene_ref": shown.scene_ref, "provenance": shown.provenance,
                      "reference_identity": reference.identity, "ambient": runtime.ambient,
                      "source_count": len(shown.sources), "shared_bookkeeper": shared is not None,
                      "player_visible": False})

    def _report_munitions(self) -> None:
        """Tell the Bookkeeper what the party has left to shoot or throw (nothing to tell when none is modelled)."""
        if self._bookkeeper is not None:
            party = {a.encounter_actor_id for a in self.definition.party.members}
            self._bookkeeper.record_munitions({k: n for k, n in self._ammo.items() if k[0] in party})

    @property
    def bookkeeper(self):
        """The Bookkeeper this combat calls for every light operation (None when lighting is not modelled)."""
        return self._bookkeeper

    def set_lighting_mode(self, mode: str) -> str:
        """Referee control (UAT lab): which game mode's light rules apply BEFORE the first round is accepted.

        Exploration and encounter let light be handled without an action budget (and exploration lets time pass);
        combat applies the declaration boundary and the one-action-per-round budget. Once the first round is accepted
        the encounter is combat, whatever was selected, and the mode can no longer be changed.
        """
        from aidm.bookkeeper.modes import GameMode
        with self._lock:
            if self._bookkeeper is None:
                raise CombatError("Illumination is not enabled for this encounter")
            if (self._round != 1 or self._round_started or self._accepted_intentions is not None
                    or self._outcome is not None or self._blocked_reason):
                raise CombatError("The game mode can only be chosen before the first round is accepted")
            try:
                target = GameMode(mode)
                if target is self._bookkeeper.mode:
                    return target.value
                self._bookkeeper.switch_mode(target, encounter_id=self.definition.encounter_id)
            except ValueError as exc:
                raise CombatError(str(exc)) from None
            before = self._version
            self._version += 1
            self._append(Phase.PRE_INITIATIVE, "LIGHTING_MODE_CHANGED", None, None,
                         {"mode": target.value, "player_visible": False}, None, before=before)
            return target.value

    def _lighting_begin_rounds(self) -> None:
        """The first accepted round makes this combat: whatever mode a referee chose, combat rules apply from here."""
        from aidm.bookkeeper.modes import GameMode
        bookkeeper = self._bookkeeper
        if bookkeeper is not None and bookkeeper.encounter_id == self.definition.encounter_id \
                and bookkeeper.mode is not GameMode.COMBAT:
            bookkeeper.switch_mode(GameMode.COMBAT, encounter_id=self.definition.encounter_id)

    def _light_positions(self) -> dict[str, tuple[float, float, float]]:
        return {n.entity_id: (n.x_ft, n.y_ft, n.z_ft) for n in self.spatial_provider.snapshot().nodes
                if n.kind != "area_origin"}

    @property
    def lighting_enabled(self) -> bool:
        return self._lighting is not None

    def _can_observe(self, actor_id: str) -> bool:
        """A combatant that is dead, withdrawn, asleep or unknown observes nothing."""
        if actor_id not in self._actors:
            return False
        fled = self._morale.escaped_actor_ids if self._morale else ()
        return not (self._is_dead(actor_id) or actor_id in fled or self._verified_unable_to_observe(actor_id))

    def _lighting_model(self):
        """The immutable visibility model for the current ledger, clock, graph and ambient state (None: unmodelled)."""
        runtime = self._lighting
        if runtime is None:
            return None
        provider = self.spatial_provider

        def positions():
            return self._light_positions()

        def line_of_sight(a, b):
            try:
                return provider.get_facts(a, b).has_line_of_sight
            except SpatialError:
                return None
        return runtime.model(graph_version=provider.snapshot().graph_snapshot_version, positions=positions,
                             los=line_of_sight, able=self._can_observe)

    def _observer_sees(self, observer_id: str, target_id: str) -> bool:
        """This observer, by its own sight, can see the target now. Unmodelled lighting never restricts."""
        if self.effect_denial(observer_id, "OBSERVE") is not None:
            return False
        model = self._lighting_model()
        return True if model is None else model.sees(observer_id, target_id)

    def _side_has_sight(self, side_id: str, target_id: str) -> bool:
        model = self._lighting_model()
        if model is None:
            return True
        return any(a.side_id == side_id and a.encounter_actor_id != target_id
                   and model.sees(a.encounter_actor_id, target_id) for a in self.definition.members)

    def _side_sees(self, actor_id: str, target_id: str) -> bool:
        """The side the actor acts with, collectively, sees an OPPOSING target. Same-side targets are never gated here."""
        if self._lighting is None:
            return True
        return self.acts_for(target_id) == self.acts_for(actor_id) or any(
            i != target_id and self._observer_sees(i, target_id) for i in self._lookouts(actor_id))

    def _lookouts(self, actor_id: str) -> list[str]:
        """Whose observations this combatant shares: its own, and those of everybody of the side it acts with.

        DES-001.4.2: so a creature that was won over is told what its friend and his companions see, like any companion of
        theirs, and no longer what its former side sees. What it alone sees stays with it: the players see with their own eyes.
        """
        side = self.acts_for(actor_id)
        return [i for i, a in self._actors.items() if i == actor_id or a.side_id == side == self.acts_for(i)]

    def _party_sees(self, target_id: str) -> bool:
        if self._lighting is None or self._actors[target_id].side_id == self._party:
            return True
        return self._side_has_sight(self._party, target_id)

    def _player_visible(self, actor) -> bool:
        """What the player may be told about: the party always, an opponent only when discovered AND currently seen."""
        if actor.side_id == self._party:
            return True
        return actor.publicly_visible and self._party_sees(actor.encounter_actor_id)

    def _unseen_damage_notice(self, actor, target, hit, damage) -> str | None:
        """The one public fact an unseen attacker's landed blow creates (DES-018.2.3, BON 23 Dec).

        A party member that loses hit points to an attacker the party cannot see is told exactly that, and only that:
        who was hurt and by how much. Never the attacker's name, side, place, weapon or approach, and never a miss or a
        blow that did no damage. The line is built here from the committed hit, so the public log, the player's view
        and the narrator all consume the same deterministic text; the complete attack stays in the private journal.
        """
        if (not hit or type(damage) is not int or damage <= 0 or target.side_id != self._party
                or self._player_visible(actor) or not self._player_visible(target)):
            return None
        return f"An unseen attacker hits {target.display_name} for {damage} damage"

    def _append_unseen_damage(self, source, target, notice, damage, *, delivery, simultaneous, fell, before) -> None:
        """Journal the redacted notice beside the private attack it reports. No attacker, place, weapon or dice here."""
        self._append(Phase(source.phase), "UNSEEN_DAMAGE_SUFFERED", None, None,
                     {"target_id": target.encounter_actor_id, "damage": damage, "delivery": delivery,
                      "simultaneous": simultaneous, "fell": fell, "source_event_seq": source.seq,
                      "player_visible": True}, notice, before=before)

    def player_can_see(self, actor_id: str) -> bool:
        with self._lock:
            return self._player_visible(self._actors[actor_id])

    # ------------------------------------------------------------------------------------------------------------
    # DES-001.3.2 (COMBAT-013): a combatant engaged in melee cannot shoot or throw, at anyone.
    # ------------------------------------------------------------------------------------------------------------
    def _engaging_opponents(self, actor_id: str, *, known_only: bool = False) -> tuple[str, ...]:
        """Opponents in melee contact with this combatant on the current graph, in encounter order.

        Contact in either direction counts: whoever can strike the shooter, or be struck by it, holds it in melee. An
        opponent that is dead, withdrawn or verifiably unable to act holds nobody. `known_only` leaves out opponents the
        combatant's own side cannot see: an order may not be refused for a reason its owner is not allowed to know. The
        execution checkpoint always uses the whole truth.
        """
        actor = self._actors[actor_id]
        fled = self._morale.escaped_actor_ids if self._morale else ()
        found = []
        for other in self.definition.members:
            ident = other.encounter_actor_id
            if (not self.fighting(actor_id, ident) or self._is_dead(ident) or ident in fled
                    or (self._condition_state is not None
                        and self._condition_state.named(ident, "ASLEEP", "CONTROLLED", "DEAD"))
                    or self._incapacitated_by_effect(ident)):
                continue
            if known_only and not (self._player_visible(other) if actor.side_id == self._party
                                   else self._side_sees(actor_id, ident)):
                continue
            if self._in_contact(actor_id, ident) or self._in_contact(ident, actor_id):
                found.append(ident)
        return tuple(found)

    def _in_contact(self, actor_id: str, target_id: str) -> bool:
        """Melee contact as a fact about positions. Computed scenes own it; an old authored fixture's melee flag may be
        set independently of its authored distance, so there it counts only at an authored contact distance."""
        if not self._melee_contact(actor_id, target_id):
            return False
        return (self.definition.battleground.computed_scene is not None
                or self.spatial_provider.get_relation(actor_id, target_id).distance_ft <= AUTHORED_CONTACT_FEET)

    def _engaged_text(self, actor, engaging, cannot="shoot or throw a weapon") -> str:
        """One sentence for the combatant's own side; an opponent it cannot see is never named."""
        shown = [self._actors[t].display_name for t in engaging
                 if actor.side_id != self._party or self._player_visible(self._actors[t])]
        names = " and ".join(filter(None, (", ".join(shown[:-1]), shown[-1]))) if shown else ""
        return (f"{actor.display_name} is engaged in melee" + (f" with {names}" if names else "")
                + f" and cannot {cannot}")

    def attack_refusal(self, actor_id: str, action: str, weapon_ref: str | None) -> AttackRefusal | None:
        """The current reason this combatant cannot make this attack with a weapon it has, or None.

        Read only, own-side knowledge only, no dice. For the conversation and the planners, so that a refusal is
        explained from the authoritative state and never reasoned out by a model. preflight_attack still decides.
        """
        with self._lock:
            actor = self._actors[actor_id]
            item = next((i for i in actor.equipped_items if i.item_ref == weapon_ref), None)
            if item is None or action not in ("ATTACK_MELEE", "ATTACK_MISSILE"):
                return None
            try:
                weapon = self.provider.weapon(weapon_ref, self.profile)
            except UnsupportedRule:
                return None
            if weapon.attack_mode not in ("both", "missile" if action == "ATTACK_MISSILE" else "melee"):
                return None
            if action == "ATTACK_MISSILE":
                if self._missile_scene is None:
                    return None
                engaging = self._engaging_opponents(actor_id, known_only=True)
                if engaging:
                    return AttackRefusal("SHOOTER_ENGAGED_IN_MELEE", self._engaged_text(actor, engaging) + ".")
                if self._ammo.get((actor_id, weapon_ref), 0) <= 0:
                    return AttackRefusal("OUT_OF_AMMUNITION",
                                         f"{actor.display_name} has nothing left to shoot or throw with the {item.label}.")
            elif self._thrown_item_exhausted(actor_id, weapon_ref):
                return AttackRefusal("OUT_OF_AMMUNITION", f"{actor.display_name} has no {item.label} left.")
            hands = self.weapon_hands_facts(actor_id, weapon_ref)
            if hands is not None and hands["fits_now"] is False and hands["taken_by_carried_lights"]:
                carried = ", ".join(s.label for s in self._lighting.ledger.held_by(actor_id))
                needs = "both hands" if hands["hands_needed"] == 2 else "a free hand"
                return AttackRefusal("HANDS_OCCUPIED_BY_LIGHT",
                                     f"{actor.display_name} needs {needs} for the {item.label} and is carrying: {carried}.")
            return None

    def target_refusal(self, actor_id: str, action: str, target_id: str | None, *, approach: bool = False) -> AttackRefusal:
        """Why an attack on this opponent, or without one on anybody, is not legal now. Ask only when it is not.

        Read only and own-side knowledge only: whoever is out of sight is called by name only when the party has seen him in
        this battle. Of anybody else the answer does not even tell whether there is such a creature.
        """
        with self._lock:
            actor, target = self._actors[actor_id], self._actors.get(target_id)
            who, melee = actor.display_name, action != "ATTACK_MISSILE"
            if target_id is None:
                return AttackRefusal("NOBODY_TO_ATTACK", f"{who} sees nobody to attack now." if melee else
                                     f"{who} has no clear shot at anybody now.")
            if target is not None and target.side_id == actor.side_id:
                return AttackRefusal("TARGET_ON_OWN_SIDE", f"{target.display_name} is on {who}'s own side.")
            if target is None or not self._player_visible(target):
                return AttackRefusal("TARGET_NOT_SEEN", "Nobody in the party can see "
                                     f"{target.display_name if target_id in self._seen_by_party else 'that target'} now.")
            fled = self._morale.escaped_actor_ids if self._morale else ()
            reason, name = self._unavailable_reason(target_id, fled, melee, actor_id), target.display_name
            guarded = self.guarded_text(actor_id, target_id, action)
            if reason not in ("TARGET_DEFEATED", "TARGET_WITHDRAWN") and guarded is not None:
                return AttackRefusal("TARGET_PROTECTED_BY_EFFECT", guarded + ".")
            if reason not in ("TARGET_DEFEATED", "TARGET_WITHDRAWN") and approach:
                reason = "TARGET_PROTECTED_BY_EFFECT"       # distance and contact are no reason for someone on the way there
            return AttackRefusal(reason, {
                "TARGET_NOT_IN_CONTACT": f"{name} is not within {who}'s reach.",
                "TARGET_NOT_VISIBLE": f"{who} cannot see {name} now.",
                "TARGET_NOT_IN_RANGE_OR_SIGHT": f"{who} has no clear shot at {name} now."}.get(
                    reason, f"{name} {self._unavailable_text(reason)}."))

    def weapon_hands_facts(self, actor_id: str, weapon_ref: str) -> dict[str, Any] | None:
        """The hands question for ONE equipped weapon, with the currently wielded weapon already put away.

        COMBAT-012: choosing a weapon replaces the one in hand, so the old weapon never counts against the new one. Only
        an equipped shield and carried lights do. None when the encounter does not model hands or they are not established.
        """
        with self._lock:
            if self._lighting is None:
                return None
            actor = self._actors[actor_id]
            available = self._lighting.hands_available(actor_id)
            shield = self._shield_hands(actor)
            total = equipment_hands(self.provider, self.profile, actor, weapon_ref, self._weapon_hands_assumed)
            if available is None or total is None:
                return None
            lights = self._lighting.ledger.hands_used_by_lights(actor_id)
            return {"hands_needed": total - shield, "taken_by_shield": shield, "taken_by_carried_lights": lights,
                    "available": available, "fits_now": total + lights <= available}

    @traced("shooter", "target")
    def _shot_record(self, shooter, target, evidence):
        """The complete authoritative evidence of one shot or refused shot, for the private execution trace."""
        nodes = {n.entity_id: [n.x_ft, n.y_ft, n.z_ft] for n in self.spatial_provider.snapshot().nodes}
        return {**evidence, "round": self._round, "phase": self._active_phase.value,
                "graph_version": self.spatial_provider.snapshot().graph_snapshot_version,
                "rules_profile": self.profile.profile_id,
                "positions_ft": {k: nodes.get(k) for k in (shooter, target) if k is not None},
                "remaining_ammunition": {w: n for (a, w), n in self._ammo.items() if a == shooter}}

    def _lose_shot_to_melee(self, actor, engaging) -> None:
        """The shot is lost at the execution checkpoint: no attack or damage roll, no ammunition, no other effect."""
        ident = actor.encounter_actor_id
        weapon = self._declared[ident].weapon_ref
        named = self._accepted_targets.get(ident)
        details = {"dice_consumed": False, "ammo_spent": False, "reason": "SHOOTER_ENGAGED_IN_MELEE",
                   "weapon_id": weapon, "private_target_preference": named,
                   "private_engaged_with": list(engaging),
                   "private_ammunition": self._ammo.get((ident, weapon), 0)}
        self._shot_record(ident, named, {"outcome": "REFUSED", **details})
        self._append(Phase.MISSILE, "NO_LEGAL_MISSILE_TARGET", actor.side_id, ident, details,
                     self._engaged_text(actor, engaging) if self._player_visible(actor) else None)

    def _geometry_allows(self, actor_id, target_id, melee) -> bool:
        """Contact (melee) or a legal shot (missile) before sight is considered."""
        if melee:
            return self._melee_contact(actor_id, target_id)
        intent = self._declared.get(actor_id)
        if intent is None or self._missile_scene is None:
            return False
        try:
            self._current_shot_facts(actor_id, target_id, intent.weapon_ref)
            return True
        except UnsupportedRule:
            return False

    def is_shield(self, item_ref: str) -> bool:
        return (getattr(self.provider, "is_shield", None) or SHIELD_REFS.__contains__)(item_ref)

    def _shield_hands(self, actor) -> int:
        return shield_hands(self.provider, actor)

    def _equipment_hands(self, actor) -> int | None:
        """Hands taken by the wielded weapon and an equipped shield; None when they cannot be established."""
        return equipment_hands(self.provider, self.profile, actor, self._wielded_refs.get(actor.encounter_actor_id),
                               self._weapon_hands_assumed)

    def _check_light_declaration(self, actor, intent) -> None:
        """A declared attack must fit the hands left by carried lights, and cannot follow a light action."""
        runtime = self._lighting
        if runtime is None or intent.action == "HOLD":
            return
        ident = actor.encounter_actor_id
        if self._bookkeeper.action_used(self._round, ident) is not None:
            raise UnsupportedRule("Combatant used its action this round to handle a light and cannot also attack")
        lights = runtime.ledger.hands_used_by_lights(ident)
        if lights == 0:
            return
        available = runtime.hands_available(ident)
        if available is None:
            raise UnsupportedRule("Hands available are not established for a combatant carrying a light")
        weapon_hands = intent.hands_required or self._weapon_hands_assumed.get(intent.weapon_ref, 0)
        shield_hands = self._shield_hands(actor)
        if weapon_hands + shield_hands + lights > available:
            raise UnsupportedRule(f"Hand occupancy: the attack needs {weapon_hands} hand(s), an equipped shield "
                                  f"{shield_hands} and carried light(s) {lights}, of {available} hands")

    def lighting_environment_facts(self) -> tuple[tuple[str, bool], ...]:
        """Environment facts for the modifier layer. Torches and magic never produce FULL_DAYLIGHT."""
        runtime = self._lighting
        return () if runtime is None else tuple(sorted(runtime.environment_facts().items()))

    def sync_lighting(self) -> int:
        """Bring light state up to the GameClock (after a round or exploration time). Returns sources burnt out."""
        with self._lock:
            return self._sync_lighting()

    def _sync_lighting(self) -> int:
        bookkeeper, runtime = self._bookkeeper, self._lighting
        self._settle_effects()
        if bookkeeper is None:
            return 0
        try:
            shown = {s.source_id for s in runtime.player_sources(party_actor_sees=self._party_sees)}
            bookkeeper.sync()
            entries = bookkeeper.expiries_since(self._expiry_cursor)
            self._expiry_cursor = bookkeeper.expiry_cursor
        except Exception:
            self._blocked_reason = "Illumination could not be synchronised with the GameClock"
            self._append(Phase.DM_END, "ILLUMINATION_SYNC_FAILED", None, None, {"player_visible": False})
            return 0
        if not entries:
            return 0
        before = self._version
        self._version += 1
        for entry in entries:
            receipt = entry.receipt
            holder = self._actors.get(receipt.holder_id) if receipt.holder_id else None
            visible = receipt.source_id in shown
            text = None
            if visible:
                text = (f"{holder.display_name}'s {receipt.label} burns out" if holder is not None
                        else f"{receipt.label} burns out")
            self._append(Phase.DM_END, "LIGHT_SOURCE_EXPIRED", holder.side_id if holder is not None else None,
                         receipt.holder_id, {"source_id": receipt.source_id, "expired_at": receipt.expired_at,
                                             "clock_seconds": entry.clock_seconds, "player_visible": visible},
                         text, before=before)
        return len(entries)

    def _combat_facts(self):
        from aidm.bookkeeper.modes import CombatFacts
        return CombatFacts(self.definition.encounter_id, self._round, bool(self.awaiting_round_declaration()))

    def _light_facts(self, actor):
        """What only the combat engine knows about this moment: Geometry positions, equipment hands, witnesses."""
        from aidm.bookkeeper.service import LightFacts
        witnesses = frozenset(side for side in self._side_ids
                              if side == actor.side_id or self._side_has_sight(side, actor.encounter_actor_id))
        return LightFacts(self._light_positions(),
                          {m.encounter_actor_id: self._equipment_hands(m) for m in self.definition.members},
                          witnesses)

    def sight_of(self, observer_id: str, target_id: str):
        """The observer's sighting of the target (basis and reason), or None when lighting is not modelled."""
        model = self._lighting_model()
        return None if model is None else model.sight(observer_id, target_id)

    def _source_row(self, source, positions) -> dict[str, Any] | None:
        runtime = self._lighting
        profile = runtime.ledger.profile(source)
        point = runtime.source_point(source, positions)
        if point is None:
            return None
        bearer = source.holder_id if source.holder_id is not None else source.anchor_id
        return {"source_id": source.source_id, "label": source.label, "emission": profile.emission,
                "radius_ft": profile.radius_ft, "point_ft": [point[0], point[1], point[2]],
                "bearer_id": bearer if bearer in self._actors else None, "grounded": source.grounded}

    def _legal_light_actions(self, actor) -> list[dict[str, Any]]:
        """Commands this actor could legally issue now: the Bookkeeper's own dry runs, offered at the boundary only."""
        ident = actor.encounter_actor_id
        if not self.awaiting_round_declaration() or not self.can_declare(ident):
            return []
        allies = [m.encounter_actor_id for m in self.definition.members
                  if m.side_id == actor.side_id and self.can_declare(m.encounter_actor_id)]
        return self._bookkeeper.legal_actions(ident, self._light_facts(actor), combat=self._combat_facts(),
                                              allies=allies)

    def lighting_actor_context(self, actor_id: str, *, weapon_ref: str | None = None) -> dict[str, Any]:
        """Authoritative lighting facts for ONE combatant's planning context: its own vision, hands and lights.

        `weapon_ref` is a weapon its player has already chosen for the pending round: the hands are then those with that
        weapon in use and the old one put away, never the weapon it is about to replace (COMBAT-012).
        Own-side knowledge only. Nothing here names an opponent the side cannot see.
        """
        with self._lock:
            runtime = self._lighting
            self._sync_lighting()
            ledger = runtime.ledger
            actor = self._actors[actor_id]
            vision = runtime.vision_for(actor_id)
            standing = self._lighting_model().point_lit(actor_id)
            used = ledger.hands_used_by_lights(actor_id)
            equipment = (self._equipment_hands(actor) if weapon_ref is None else
                         equipment_hands(self.provider, self.profile, actor, weapon_ref, self._weapon_hands_assumed))
            available = runtime.hands_available(actor_id)
            held = []
            for source in ledger.held_by(actor_id):
                profile = runtime.ledger.profile(source)
                held.append({"source_id": source.source_id, "label": source.label, "state": source.state.value,
                             "emission": profile.emission, "radius_ft": profile.radius_ft,
                             "remaining_seconds": ledger.remaining_at(source)})
            infravision = vision.infravision_range if vision is not None else None
            return {
                "mode": self._bookkeeper.mode.value,
                "own_vision": {"profile": vision.profile_code if vision is not None else None,
                               "infravision_ft": infravision,
                               "standing_in_light": None if standing is None else standing.lit,
                               "infravision_usable_now": bool(infravision and standing is not None
                                                              and not standing.lit and not standing.unknown)},
                "hands": {"available": available, "taken_by_equipment": equipment, "taken_by_carried_lights": used,
                          "free": (None if available is None or equipment is None
                                   else max(0, available - equipment - used))},
                "carried_lights": held,
                "light_action_used_this_round": self._bookkeeper.action_used(self._round, actor_id) is not None,
                "light_intentions_completed_this_round": self._completed_light_rows(actor_id),
                "legal_light_actions": self._legal_light_actions(actor),
                "light_actions_orderable_in_round_plan": False,
            }

    def _completed_light_rows(self, actor_id: str) -> list[dict[str, Any]]:
        """What the host has ALREADY carried out for this combatant at this declaration boundary, in plain facts.

        A completed light intention is finished business: it is not an order for the round plan, never a reason to ask
        the player anything, and never a refusal. Own-side facts only.
        """
        ledger = self._lighting.ledger
        rows = []
        for done in self.lighting_done_this_round((actor_id,)):
            source = ledger.get(done["source_id"])
            rows.append({"command": done["command"], "source_id": done["source_id"],
                         "label": source.label if source is not None else None,
                         "to_actor_id": done["to_actor_id"]})
        return rows

    def lighting_equipment(self, actor_id: str) -> list[dict[str, str]]:
        """What this combatant has equipped (read only), so a typed lighting tool can see what occupies its hands.

        Nothing here, and no lighting tool, can wield, drop or stow equipment: a full hand refuses the light command.
        """
        with self._lock:
            return [{"item_ref": item.item_ref, "label": item.label} for item in self._actors[actor_id].equipped_items]

    def lighting_context(self, required, *, human: bool) -> dict[str, Any]:
        """Side-level lighting facts for a planning packet: what this side knows of the light, no more."""
        with self._lock:
            runtime = self._lighting
            side = self._party if human else self._actors[required[0]].side_id
            self._sync_lighting()
            positions = self._light_positions()
            shown = runtime.sources_for_side(side, side_sees_actor=lambda a: self._side_has_sight(side, a))
            rows = []
            for source in shown:
                row = self._source_row(source, positions)
                if row is not None:
                    bearer = row["bearer_id"]
                    row["own_side"] = bool(bearer in self._actors and self._actors[bearer].side_id == side)
                    rows.append(row)
            return {"ambient": runtime.ambient, "clock_seconds": runtime.ledger.now,
                    "ledger_version": runtime.ledger.version,
                    "light_sources_known_to_your_side": rows,
                    "constraints": [
                        "A combatant can only attack an opponent it currently sees; opponents your side does not "
                        "see are not listed and cannot be targeted.",
                        "Light radii are exact rule distances: a point farther than the radius from every active "
                        "light is dark unless it is daylight.",
                        "Infravision works only for a viewer standing in the dark, within its range, on a warm target; "
                        "it never works in lit space."]}

    _LIGHT_EVENTS = {"IGNITE": ("LIGHT_SOURCE_IGNITED", "lights"),
                     "EXTINGUISH": ("LIGHT_SOURCE_EXTINGUISHED", "puts out"),
                     "DROP": ("LIGHT_SOURCE_DROPPED", "puts down"),
                     "PICK_UP": ("LIGHT_SOURCE_PICKED_UP", "picks up"),
                     "TRANSFER": ("LIGHT_SOURCE_TRANSFERRED", "hands over"),
                     "REFUEL": ("LIGHT_SOURCE_REFUELLED", "refuels")}

    def _light_gate(self, command, *, preview: bool):
        """The combat-side checks only the engine can make; None when the Bookkeeper may be asked."""
        from aidm.illumination.ledger import LightCommand
        bookkeeper = self._bookkeeper
        if bookkeeper is None:
            raise CombatError("Illumination is not enabled for this encounter")
        if not isinstance(command, LightCommand):
            raise CombatError("Typed light command required")
        if self._outcome is not None or self._blocked_reason:
            return bookkeeper.refuse(command, "ENCOUNTER_NOT_ACTIVE", "The encounter is not accepting actions",
                                     preview=preview)
        self._sync_lighting()
        if self._blocked_reason:
            return bookkeeper.refuse(command, "ENCOUNTER_NOT_ACTIVE", "The encounter is not accepting actions",
                                     preview=preview)
        actor = self._actors.get(command.actor_id)
        if actor is None or not self.can_declare(command.actor_id):
            return bookkeeper.refuse(command, "ACTOR_CANNOT_ACT", "That combatant cannot act", preview=preview)
        if command.to_actor_id is not None and command.to_actor_id not in self._actors:
            return bookkeeper.refuse(command, "RECEIVER_INVALID", "No such receiving combatant", preview=preview)
        if command.to_actor_id is not None and not self.can_declare(command.to_actor_id):
            return bookkeeper.refuse(command, "RECEIVER_CANNOT_ACT", "That combatant cannot take a light now",
                                     preview=preview)
        return None

    def preview_light_command(self, command):
        """Dry run of light_command for a referee or UAT control: the same rules and refusal codes, nothing changes."""
        with self._lock:
            refusal = self._light_gate(command, preview=True)
            if refusal is not None:
                return refusal
            actor = self._actors[command.actor_id]
            return self._bookkeeper.preview_light(command, self._light_facts(actor), combat=self._combat_facts())

    def light_command(self, command):
        """Run one light command through the Bookkeeper at the pre-initiative declaration boundary.

        The Bookkeeper owns the rules (game-mode permission and cost, access, hands, fuel). The engine supplies the
        facts only it knows (who can act, Geometry positions, hands taken by equipment, who sees the actor) and
        records the committed result. A rejection changes nothing.
        """
        with self._lock:
            refusal = self._light_gate(command, preview=False)
            if refusal is not None:
                return refusal
            actor = self._actors[command.actor_id]
            facts, combat = self._light_facts(actor), self._combat_facts()
            # Witnessed as it happened: whether the party sees the actor is judged BEFORE the light changes.
            visible = self._player_visible(actor)
            receiver_visible = (command.to_actor_id is not None
                                and self._player_visible(self._actors[command.to_actor_id]))
            receipt = self._bookkeeper.light(command, facts, combat=combat)
            if not receipt.changed:
                return receipt
            before = self._version
            self._version += 1
            kind, verb = self._LIGHT_EVENTS[command.kind.value]
            source = self._lighting.ledger.get(command.source_id)
            text = None
            if visible:
                text = f"{actor.display_name} {verb} {source.label}"
                if receiver_visible:
                    text += f" to {self._actors[command.to_actor_id].display_name}"
            self._append(Phase.PRE_INITIATIVE, kind, actor.side_id, actor.encounter_actor_id,
                         {"command_id": command.command_id, "source_id": command.source_id,
                          "profile_code": source.profile_code, "kind": command.kind.value,
                          "round_index": self._round, "consumed_action": receipt.consumed_action,
                          "mode": receipt.mode, "time_cost_seconds": receipt.time_cost_seconds,
                          "ledger_version": receipt.ledger_version, "detail": deepcopy(dict(receipt.detail)),
                          "receiver_id": command.to_actor_id, "player_visible": visible},
                         text, before=before)
            return receipt

    def _journal_refused_light(self, proposal, code, message) -> None:
        """A private record that an autonomous combatant's light command was not carried out, and why (never player-visible)."""
        actor = self._actors.get(proposal.actor_id)
        before = self._version
        self._version += 1
        self._append(Phase.PRE_INITIATIVE, "NPC_LIGHT_COMMAND_REFUSED", None if actor is None else actor.side_id,
                     proposal.actor_id, {"command": proposal.command, "source_id": proposal.source_id,
                                         "receiver_id": proposal.to_actor_id, "code": code, "message": message,
                                         "tactical_reason": proposal.quote, "player_visible": False},
                     None, before=before)

    def _commit_autonomous_lights(self, proposals, declared, dropped=()) -> None:
        """Carry out the light commands autonomous combatants proposed, in roster order, through the typed Bookkeeper tools.

        Python decides: each proposal is previewed and then executed as a typed NPC tool call, so action cost, reach,
        hands and fuel are the Bookkeeper's, exactly as for a player. A refusal changes nothing and never blocks the
        others; it is journalled privately with the Bookkeeper's reason and the combatant simply keeps its declared
        order. Two protections the plan check cannot make on its own: a command that spends a combatant's action is
        refused when that combatant also declared an attack, and a hand-over is refused when the receiver's declared
        attack would no longer fit its hands (either would block the round when it starts). `dropped` are commands
        the planner already left out on its last permitted attempt, as (proposal, code, message): they are only recorded.
        """
        from hashlib import sha256
        from aidm.bookkeeper.light_tools import LightToolbox, ToolRole
        roster = {m.encounter_actor_id: n for n, m in enumerate(self.definition.members)}
        for left_out, code, message in dropped:
            self._journal_refused_light(left_out, code, message)
        for proposal in sorted(proposals, key=lambda p: roster.get(p.actor_id, len(roster))):
            actor = self._actors.get(proposal.actor_id)
            arguments = {"actor_id": proposal.actor_id, "source_id": proposal.source_id,
                         **({"to_actor_id": proposal.to_actor_id} if proposal.to_actor_id is not None else {})}
            code = message = None
            if actor is None or actor.controller is not Controller.AGENT:
                code, message = "ACTOR_NOT_AUTONOMOUS", "Only an autonomous combatant plans its own light handling"
            else:
                namespace = "npc-" + sha256(f"{self.definition.encounter_id}|{self._round}|{actor.encounter_actor_id}"
                                            .encode()).hexdigest()[:24]
                toolbox = LightToolbox(self, role=ToolRole.NPC, actors=(proposal.actor_id,), namespace=namespace)
                dry = toolbox.call(proposal.tool, arguments, preview=True)
                intent = declared.get(proposal.actor_id)
                if not dry.accepted:
                    code, message = dry.code, dry.message
                elif dry.consumed_action and intent is not None and intent.action != "HOLD":
                    code, message = "ACTION_REPLACES_ATTACK", "That light action replaces the combatant's declared attack"
                elif proposal.command == "TRANSFER" and self._handover_would_overfill(proposal, declared):
                    code, message = "RECEIVER_HANDS_COMMITTED", "The receiver's declared attack needs that hand"
                else:
                    receipt = toolbox.run((proposal,)).receipts[0]
                    if receipt.accepted:
                        continue
                    code, message = receipt.code, receipt.message
            self._journal_refused_light(proposal, code, message)

    def _handover_would_overfill(self, proposal, declared) -> bool:
        """True when handing this light over would leave the receiver's DECLARED attack without the hands it needs."""
        intent = declared.get(proposal.to_actor_id)
        if intent is None or intent.action == "HOLD":
            return False
        runtime, receiver = self._lighting, self._actors[proposal.to_actor_id]
        source = runtime.ledger.get(proposal.source_id)
        available = runtime.hands_available(proposal.to_actor_id)
        if source is None or available is None:
            return True
        weapon_hands = intent.hands_required or self._weapon_hands_assumed.get(intent.weapon_ref, 0)
        return (weapon_hands + self._shield_hands(receiver) + runtime.ledger.hands_used_by_lights(proposal.to_actor_id)
                + runtime.ledger.hands_required(source)) > available

    def light_action_spent(self, actor_id: str) -> bool:
        """True when this combatant has already spent its one action this round handling a light (read only).

        The Bookkeeper's own round latch is the authority; a free command (putting a light down) never sets it.
        """
        with self._lock:
            return self._bookkeeper is not None and self._bookkeeper.action_used(self._round, actor_id) is not None

    def lighting_done_this_round(self, actor_ids) -> list[dict[str, Any]]:
        """Light commands already committed at THIS declaration boundary by the named combatants, oldest first.

        Read-only. It lets a conversation model see that an earlier message in the same unfinished declaration has
        already been carried out, so it never proposes it a second time.
        """
        kinds = {kind for kind, _ in self._LIGHT_EVENTS.values()}
        wanted = set(actor_ids)
        with self._lock:
            return [{"actor_id": e.actor_id, "command": e.details["kind"], "source_id": e.details["source_id"],
                     "to_actor_id": e.details["receiver_id"]}
                    for e in self.journal_for_round(self._round) if e.kind in kinds and e.actor_id in wanted]

    def lighting_state(self, *, scope: str = "player") -> dict[str, Any] | None:
        """Authoritative lighting facts, or None when lighting is not modelled.

        scope="player" is the player-safe projection: only sources the party carries, sees or learned of, and no
        burn budgets. scope="authority" is the full UAT diagnostic view and must never reach a player route.
        """
        if scope not in ("player", "authority"):
            raise CombatError("Unknown lighting scope")
        with self._lock:
            runtime = self._lighting
            if runtime is None:
                return None
            self._sync_lighting()
            ledger = runtime.ledger
            positions = self._light_positions()

            def row(source) -> dict[str, Any] | None:
                return self._source_row(source, positions)
            if scope == "player":
                shown = runtime.player_sources(party_actor_sees=self._party_sees)
                rows = []
                for source in shown:
                    entry = row(source)
                    if entry is None:
                        continue
                    mine = (entry["bearer_id"] in self._actors
                            and self._actors[entry["bearer_id"]].side_id == self._party)
                    # A party member knows how long its own light has left; nobody learns an opponent's.
                    entry["own_side"] = mine
                    entry["remaining_seconds"] = ledger.remaining_at(source) if mine else None
                    rows.append(entry)
                return {"enabled": True, "ambient": runtime.ambient, "clock_seconds": ledger.now,
                        "ledger_version": ledger.version, "sources": rows}
            model = self._lighting_model()
            sources = []
            for source in ledger.sources():
                entry = row(source) or {"source_id": source.source_id, "label": source.label}
                entry.update({"profile_code": source.profile_code, "state": source.state.value,
                              "remaining_seconds": ledger.remaining_at(source),
                              "expires_at": source.expires_at, "holder_id": source.holder_id,
                              "anchor_id": source.anchor_id,
                              "position_ft": None if source.position is None else list(source.position),
                              "known_to_sides": sorted(source.known_to_sides),
                              "ever_extinguished": source.ever_extinguished})
                sources.append(entry)
            sight = []
            for observer in self.definition.members:
                for target in self.definition.members:
                    if observer.side_id != target.side_id:
                        found = model.sight(observer.encounter_actor_id, target.encounter_actor_id)
                        sight.append({"observer_id": found.observer_id, "target_id": found.target_id,
                                      "visible": found.visible, "basis": found.basis, "reason": found.reason,
                                      "light_source_ids": list(found.light_source_ids)})
            return {"enabled": True, "ambient": runtime.ambient, "clock_seconds": ledger.now,
                    "ledger_version": ledger.version, "ambient_version": runtime.ambient_version,
                    "scene_ref": self._lighting_scene.scene_ref, "scene_provenance": self._lighting_scene.provenance,
                    "reference_identity": runtime.reference.identity, "reference_origin": runtime.reference.origin,
                    "reach_ft": runtime.reach_ft(), "sources": sources, "sight": sight,
                    "fuel_flasks": {m.encounter_actor_id: ledger.fuel_flasks(m.encounter_actor_id)
                                    for m in self.definition.members},
                    "actions_used": self._bookkeeper.actions_used(self._round),
                    "mode": self._bookkeeper.mode.value,
                    "mode_rules": {"summary": self._bookkeeper.rules.summary,
                                   "time_cost_seconds": self._bookkeeper.rules.time_cost_seconds,
                                   "basis": self._bookkeeper.rules.basis},
                    "actors": [{"actor_id": m.encounter_actor_id, "side_id": m.side_id,
                                "vision_profile": (runtime.vision_for(m.encounter_actor_id).profile_code
                                                   if runtime.vision_for(m.encounter_actor_id) else None),
                                "infravision_ft": (runtime.vision_for(m.encounter_actor_id).infravision_range
                                                   if runtime.vision_for(m.encounter_actor_id) else None),
                                "hands_available": runtime.hands_available(m.encounter_actor_id),
                                "equipment_hands": self._equipment_hands(m),
                                "carried_light_hands": ledger.hands_used_by_lights(m.encounter_actor_id)}
                               for m in self.definition.members],
                    "metrics": {"model_builds": runtime.metrics.model_builds,
                                "build_ns_total": runtime.metrics.build_ns_total,
                                "build_ns_max": runtime.metrics.build_ns_max,
                                "cache_hits": runtime.metrics.cache_hits}}

    def set_ambient_light(self, ambient: str) -> bool:
        """Trusted environment change (UAT lab or reviewed fixture), never player or model input.

        Bumps the engine version so every reader sees the new lighting. Only legal at a declaration boundary.
        """
        with self._lock:
            runtime = self._lighting
            if runtime is None:
                raise CombatError("Illumination is not enabled for this encounter")
            if not self.awaiting_round_declaration() or self._outcome is not None:
                raise CombatError("Ambient light can only change at a declaration boundary")
            before = self._version
            try:
                changed = self._bookkeeper.set_ambient(ambient, combat=self._combat_facts())
            except ValueError as exc:  # BookkeeperError and LightingError
                raise CombatError(str(exc)) from None
            if changed:
                self._version += 1
                self._append(Phase.PRE_INITIATIVE, "AMBIENT_LIGHT_CHANGED", None, None,
                             {"ambient": runtime.ambient, "ambient_version": runtime.ambient_version,
                              "player_visible": False}, None, before=before)
            return changed

    def __init__(self, definition: EncounterDefinition | FixtureDefinition, *,
                 surprise: SurpriseResult, roller: DiceRoller, dice: DiceKit,
                 profile: RuleProfile, session_id: str,
                 provider: ReferenceProvider | None = None,
                 morale_subjects: tuple[MoraleSubject, ...] = (),
                 condition_state: ConditionStateService | None = None,
                 modifier_required: bool = False,
                 condition_runtime: CombatConditionRuntime | None = None,
                 clock_runtime: CombatClockRuntime | None = None,
                 round_intentions: Callable[[int], tuple[AttackIntent, ...]] | None = None,
                 missile_scene: MissileScene | None = None,
                 managed_rounds: bool = False,
                 round_movement=None, movement_allowances=None,
                 fixture_target_immobile=None, reviewed_movement=None, dead_occupancy=None,
                 lighting=None, effects=None, casting=None) -> None:
        self.effects = None
        self._accepted_spells: dict[str, Any] = {}      # DES-001.4.2: this round's orders to cast or release, by caster
        self._seen_by_party: set[str] = set()           # everybody whom a player view has shown so far in this battle
        self._effect_expiry_cursor = 0
        self._effect_changes_seen: list = []
        self._effects_told: set[str] = set()            # the effects whose beginning the players were told
        if not isinstance(surprise, SurpriseResult):
            raise CombatError("Resolved surprise input is required")
        definition = definition.encounter if isinstance(definition, FixtureDefinition) else definition
        if not isinstance(definition, EncounterDefinition) or len(definition.sides) != 2:
            raise CombatError("This first combat slice requires exactly two validated sides")
        if surprise.encounter_id != definition.encounter_id or surprise.rules_profile_ref != profile.profile_id:
            raise CombatError("Surprise/encounter/rules-profile mismatch")
        side_ids = tuple(s.side_id for s in definition.sides)
        if surprise.kind is SurpriseKind.SURPRISING_SIDE and surprise.surprising_side_id not in side_ids:
            raise CombatError("Unknown surprising side")
        if not isinstance(roller, DiceRoller) or not isinstance(dice, DiceKit) or not isinstance(profile, RuleProfile):
            raise CombatError("Explicit injected roller, dice kit and rules profile required")
        if not isinstance(session_id, str) or re.fullmatch(r"[A-Za-z0-9][\w.:-]{0,127}", session_id) is None:
            raise CombatError("Invalid combat session ID")
        for side in definition.sides:
            if side.side_id not in dice.initiative or dice.initiative[side.side_id].sides != 6:
                raise CombatError("Every side needs a selected d6")
        for actor in definition.members:
            if actor.encounter_actor_id not in dice.attack or dice.attack[actor.encounter_actor_id].sides != 20:
                raise CombatError("Every actor needs a selected d20")
            if actor.encounter_actor_id not in dice.damage or not isinstance(dice.damage[actor.encounter_actor_id], Die):
                raise CombatError("Every actor needs an explicit selected damage die")
        self.definition = definition
        if (definition.battleground.computed_scene is not None and
                definition.battleground.computed_scene.profile_ref != profile.profile_id):
            raise CombatError("Computed geometry profile mismatch")
        self.spatial_provider = definition.battleground.spatial_provider()
        self.surprise = surprise
        self.roller = roller
        self.dice = dice
        # Compose the shared service here, not at module import: the public
        # saving_throws module imports raw dice through combat's package.
        # Eager engine imports would otherwise create a circular dependency.
        from aidm.saving_throws import SavingThrowTool
        self.saving_throws = SavingThrowTool(roller, lambda actor_id: dice.attack[actor_id])
        self.profile = profile
        self.session_id = session_id
        self.provider = provider if provider is not None else PrototypeReferenceProvider()
        # Authoritative snapshots are validated before any initiative or state changes.
        validator = getattr(self.provider, 'validate_encounter', None)
        if callable(validator):
            try:
                validator(definition.members, profile, dice)
            except UnsupportedRule as exc:
                raise CombatError(str(exc)) from None
        self._actors = {a.encounter_actor_id: a for a in definition.members}
        self._clashes: dict[str, set[str]] = {}     # influence -> who has exchanged attacks with that creature under it
        self._standing_orders = {a.source_ref:a.standing_orders for a in definition.party.members
                                 if a.commanding_pc_ref is not None}
        # Bounded encounter-local observation receipts, not authoritative actor
        # positions or continuity. Keyed by observer and known party member.
        self._npc_ally_observations = {}
        self._side_ids = side_ids
        self._party = definition.party.side.side_id
        self._hp = {a.encounter_actor_id: a.hp_current for a in definition.members}
        self._version = 0
        self._lighting = None
        self._bookkeeper = None
        self._lighting_scene = None
        self._weapon_hands_assumed: dict[str, int] = {}    # the lit scene's reviewed hands for undefined weapons
        self._expiry_cursor = 0
        self._round = 1
        self._events: list[CombatEvent] = []
        self._pending: Decision | None = None
        self._queue: list[str] = []
        self._queue_index = 0
        self._side_order: list[str] = []
        self._side_index = 0
        # Trusted declaration adapter; the legacy UI has no pre-initiative
        # whole-party declaration contract yet (DES-004.3.1).
        if round_intentions is not None and not callable(round_intentions):
            raise CombatError("Invalid round intention provider")
        if type(managed_rounds) is not bool or (managed_rounds and round_intentions is not None):
            raise CombatError("Managed declarations require exclusive round ownership")
        self._managed_rounds = managed_rounds
        # Separate typed reviewed authority; synthetic callbacks cannot activate it.
        from aidm.computed_geometry import REVIEWED_PROVENANCE
        graph=definition.battleground.spatial_snapshot
        reviewed_graph=graph is not None and graph.provenance==REVIEWED_PROVENANCE
        self._reviewed_movement=reviewed_movement
        self._dead_occupancy_policy=None
        if reviewed_graph or reviewed_movement is not None:
            from aidm.reviewed_movement import ReviewedMovementSnapshot
            if (not reviewed_graph or not isinstance(reviewed_movement,ReviewedMovementSnapshot)
                    or not managed_rounds or round_movement is not None
                    or movement_allowances is not None or fixture_target_immobile is not None):
                raise CombatError("Explicit reviewed movement authority required")
            try:
                reviewed_movement.validate(definition,profile,self.provider)
            except ValueError as exc:
                raise CombatError("Reviewed movement preflight failed") from exc
            movement_allowances=lambda r:reviewed_movement.grants(r,self._version)
        self._movement_enabled = round_movement is not None or movement_allowances is not None
        if self._movement_enabled and (profile.stationary_fixture
                or definition.battleground.computed_scene is None
                or not definition.battleground.computed_scene.contact_melee
                or (managed_rounds and (round_movement is not None or not callable(movement_allowances)))
                or (not managed_rounds and (not callable(round_movement)
                                            or round_intentions is None or movement_allowances is not None))):
            raise CombatError("Movement requires explicit trusted round authority")
        if fixture_target_immobile is not None and (not self._movement_enabled or not callable(fixture_target_immobile)):
            raise CombatError("Explicit synthetic mobility authority required")
        self._fixture_target_immobile=fixture_target_immobile
        self._movement_allowances = movement_allowances
        self._collective_assessments = {}
        self._pending_collective_assessments = {}
        self._accepted_moves = ()
        self._accepted_grants = ()
        self._grant_snapshot = None
        self._round_movement = (lambda _: (self._accepted_moves,self._accepted_grants)
                                if managed_rounds else None) if self._movement_enabled and managed_rounds else round_movement
        self._movement_done = set()
        self._reserved_defenders = {}
        self._round_moved_actor_ids = set()
        self._side_phase_steps = []
        self._accepted_intentions: tuple[AttackIntent, ...] | None = None
        self._accepted_targets: dict[str, str | None] = {}
        self._target_only: frozenset[str] = frozenset()
        # DES-004.3.11 pending player replacement decision and its answers,
        # keyed by (round, actor, phase). Cleared at every round boundary.
        self._replacement: ReplacementRequest | None = None
        self._replacement_choices: dict[tuple[int, str, str], tuple[str, str | None]] = {}
        self._accepted_tactics = {}
        self._accepted_text: str | None = None
        self._accepted_correlation: str | None = None
        self._fixture_dice = dice
        self._wielded_refs = {a.encounter_actor_id: a.selected_weapon_ref for a in definition.members}
        self._round_intentions = (lambda _: self._accepted_intentions) if managed_rounds else round_intentions
        if missile_scene is not None and (not isinstance(missile_scene, MissileScene)
                or not profile.missile_enabled or self._round_intentions is None
                or (modifier_required and reviewed_movement is None) or profile.magic_enabled
                or (not profile.stationary_fixture and not self._movement_enabled)
                or definition.battleground.spatial_snapshot is None):
            raise CombatError("Missile scene requires typed intentions and supported ordinary attacks")
        self._missile_scene = missile_scene
        self._ammo = {(a, w): n for a, w, n in missile_scene.ammunition} if missile_scene else {}
        if missile_scene is not None:
            if (any(a not in self._actors or not any(i.item_ref == w for i in self._actors[a].equipped_items)
                    for a, w in self._ammo)
                    or any(c.attacker not in self._actors or c.target not in self._actors
                           for c in missile_scene.cover)):
                raise CombatError("Missile scene references unknown actor or equipment")
        self._active_phase = Phase.MELEE
        self._declared: dict[str, AttackIntent] = {}
        self._previous_declared: dict[str, AttackIntent] = {}
        self._lanes: list[InitiativeLane] = []
        self._lane_cursor = 0
        self._processed_ids: set[str] = set()
        self._outcome: str | None = None
        self._blocked_reason: str | None = None
        self._modifier_pause_attempts: int | None = None
        self._opening = surprise.kind is SurpriseKind.SURPRISING_SIDE
        self._round_started = False
        self._simultaneous = False
        self._simultaneous_effects: list[dict[str, Any]] = []
        self._lock = RLock()
        self._initial_hp = dict(self._hp)
        if condition_runtime is not None:
            if (not isinstance(condition_runtime, CombatConditionRuntime)
                    or condition_runtime.encounter_id != definition.encounter_id
                    or (condition_state is not None and condition_state is not condition_runtime.conditions)):
                raise CombatError("Invalid condition runtime composition")
            condition_state = condition_runtime.conditions
        self.condition_runtime = condition_runtime
        if clock_runtime is not None and (condition_runtime is not None or
                not isinstance(clock_runtime, CombatClockRuntime) or
                clock_runtime.encounter_id != definition.encounter_id):
            raise CombatError("Invalid or duplicate clock composition")
        self.clock_runtime = condition_runtime if condition_runtime is not None else clock_runtime
        self._condition_state = condition_state
        self._dead_occupancy_policy = reviewed_movement.dead_occupancy_policy if reviewed_movement is not None else dead_occupancy
        self._refresh_dead_occupancy()
        # The specialist Combat Agent supplies a typed proposal BEFORE submit;
        # this deterministic engine never calls an LLM or parses narratives.
        if type(modifier_required) is not bool:
            raise CombatError("Invalid modifier capability flag")
        self._modifier_required = modifier_required
        self._batch_modifier_enabled = False
        self._modifier_ledger = ModifierLedger()
        self._morale: MoraleProcessor | None = None
        self._morale_recorded_events: set[int] = set()
        self._morale_condition_ids: set[str] = set()
        self._morale_leadership_events: set[tuple[str, str]] = set()
        if profile.morale_enabled:
            if dice.morale is None or type(morale_subjects) is not tuple:
                raise CombatError("Enabled morale needs selected 2d6 and typed subject fixtures")
            if condition_state is not None and not isinstance(condition_state, ConditionStateService):
                raise CombatError("Morale condition source must be the trusted ConditionStateService")
            if any(a.hp_current <= 0 or a.status_tags for a in definition.members):
                raise CombatError("Initial morale baseline requires active, unconditioned actors")
            groups = []
            for force in definition.opposing_forces:
                for group in force.groups:
                    if group.morale_rating is None or group.monster_definition_ref is None:
                        raise CombatError("Monster group is missing source-backed morale score")
                    groups.append(MoraleSubject(
                        group.group_id,
                        (MoraleSubjectType.SINGLE_MONSTER if len(group.member_actor_ids) == 1
                         else MoraleSubjectType.MONSTER_GROUP),
                        group.member_actor_ids, group.morale_rating,
                        group.monster_definition_ref,
                    ))
            if any(a.origin is Origin.NPC and
                   not any(s.kind is MoraleSubjectType.RETAINER and
                           a.encounter_actor_id in s.actor_ids for s in morale_subjects)
                   for a in definition.party.members):
                raise CombatError("Retainer requires explicitly sourced morale fixture")
            facts = tuple(MoraleActor(a.encounter_actor_id, a.origin.value,
                                     a.hp_current, a.hp_current) for a in definition.members)
            try:
                self._morale = MoraleProcessor(
                    tuple(groups) + morale_subjects, facts,
                    roller=roller, dice=dice.morale,
                )
            except MoraleError as exc:
                raise CombatError(str(exc)) from None
        self._append(Phase.PRE_INITIATIVE, "SURPRISE_INPUT_ACCEPTED", None, None,
                     {"kind": surprise.kind.value, "source_event_id": surprise.source_event_id,
                      "resolved_by": surprise.resolved_by, "surprising_side_id": surprise.surprising_side_id,
                      "rules_profile_ref": profile.profile_id,
                      "house_rule_overlays": list(profile.house_rule_overlays)})
        if self._morale is not None:
            self._record_morale_events(self._morale.journal(), initial=True)
        if lighting is not None:
            self._init_lighting(lighting)
        if effects is not None:
            self._init_effects(effects)
        if casting is not None:
            self._init_casting(casting)

    @property
    def version(self) -> int:
        return self._version

    @property
    def round_index(self) -> int:
        return self._round

    @property
    def outcome(self) -> str | None:
        return self._outcome

    def _append(self, phase: Phase, kind: str, side: str | None, actor: str | None,
                details: dict[str, Any], public_message: str | None = None,
                *, before: int | None = None) -> None:
        self._events.append(CombatEvent(len(self._events) + 1, self.definition.encounter_id,
                                        self.session_id, self._round, phase.value, kind,
                                        side, actor, self._version if before is None else before,
                                        self._version, deepcopy(details), public_message))

    def record_saving_throw(self, receipt, about: str) -> None:
        """A saving throw that a combat rule asked for, in the journal with its complete arithmetic. A spell records its own."""
        with self._lock:
            actor = self._actors[receipt.request.actor_id]
            self._append(self._active_phase, "SAVING_THROW", actor.side_id, actor.encounter_actor_id,
                         {"saving_throw": saving_throw(receipt), "about": f"for: {about}"},
                         f"{actor.display_name} makes a saving throw" if actor.side_id == self._party else None)

    def journal(self) -> tuple[CombatEvent, ...]:
        """Defensive immutable-order copy; event details are not writable aliases."""
        with self._lock:
            return tuple(deepcopy(self._events))

    def journal_for_round(self, round_index: int) -> tuple[CombatEvent, ...]:
        """Bounded defensive projection of a single round, newest first scan."""
        with self._lock:
            selected=[]
            for event in reversed(self._events):
                if event.round_index<round_index:
                    break
                if event.round_index==round_index:
                    selected.append(event)
            return tuple(deepcopy(selected[::-1]))

    def record_modifier_attempt_warning(
            self, context: ModifierContext, attempt: int,
            max_attempts: int, error_code: str) -> None:
        """Private, source-redacted WARNING for every failed LLM request.

        Audit only: no dice consumption, HP/status changes, queue advances,
        effect-ledger commits or state-version increments.
        """
        with self._lock:
            if (not self._modifier_required
                    or not isinstance(context,ModifierContext)
                    or context.encounter_id != self.definition.encounter_id
                    or context.state_version != self._version
                    or context.round_index != self._round
                    or context.actor_id not in self._actors
                    or type(attempt) is not int
                    or type(max_attempts) is not int
                    or not 1 <= attempt <= max_attempts
                    or error_code not in ("INVALID_MODIFIER_CONTRACT",
                                          "INCOMPLETE_MODIFIER_REVIEW",
                                          "MODEL_UNAVAILABLE",
                                          "MODEL_RUNTIME_FAILURE",
                                          "MODEL_NEEDS_RULING")):
                raise CombatError("Invalid modifier warning context")
            self._append((Phase.MORALE if context.event_kind == "MORALE_RECHECK"
                          else Phase.MELEE),"MODIFIER_LLM_ATTEMPT_WARNING",
                         self._actors[context.actor_id].side_id,
                         context.actor_id,{
                             "severity":"WARNING",
                             "event_id":context.event_id,
                             "attempt":attempt,
                             "max_attempts":max_attempts,
                             "error_code":error_code,
                             "dice_consumed":False,
                             "state_mutated":False,
                             "player_visible":False,
                         })

    def pause_modifier_interpretation(
            self, context: ModifierContext, attempts: int) -> None:
        """Hard-stop after the configured limit, proven by the final warning."""
        with self._lock:
            if (not self._modifier_required
                    or not isinstance(context,ModifierContext)
                    or context.encounter_id != self.definition.encounter_id
                    or context.state_version != self._version
                    or context.round_index != self._round
                    or context.actor_id not in self._actors
                    or type(attempts) is not int or attempts < 1):
                raise CombatError("Invalid modifier pause context")
            if self._blocked_reason is not None:
                return
            last = self._events[-1] if self._events else None
            if (last is None or last.kind != "MODIFIER_LLM_ATTEMPT_WARNING"
                    or last.actor_id != context.actor_id
                    or last.state_version_after != self._version
                    or last.details.get("event_id") != context.event_id
                    or last.details.get("attempt") != attempts
                    or last.details.get("max_attempts") != attempts):
                raise CombatError("Modifier retry limit not exhausted")
            self._modifier_pause_attempts = attempts
            self._blocked_reason = (
                f"Modifier LLM retries exhausted after {attempts} attempts; "
                "manual investigation required")
            self._append((Phase.MORALE if context.event_kind == "MORALE_RECHECK"
                          else Phase.MELEE),"MODIFIER_LLM_RETRIES_EXHAUSTED",
                         self._actors[context.actor_id].side_id,
                         context.actor_id,{
                             "severity":"ERROR",
                             "event_id":context.event_id,
                             "attempts":attempts,
                             "status":"PAUSED_FOR_INVESTIGATION",
                             "dice_consumed":False,
                             "state_mutated":False,
                             "player_visible":False,
                         })

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"encounter_id": self.definition.encounter_id, "session_id": self.session_id,
                    "version": self._version, "round_index": self._round,
                    "hp": dict(self._hp), "outcome": self._outcome,
                    "simultaneous_exchange_pending": self._simultaneous,
                    "pending_actor": self._pending.actor_id if self._pending else None,
                    "status": self.status().value,
                    "modifier_pause_attempts": self._modifier_pause_attempts,
                    "rules_profile_ref": self.profile.profile_id,
                    "house_rule_overlays": list(self.profile.house_rule_overlays),
                    **({"standing_orders": self.standing_orders_for_bookkeeper()} if self._standing_orders else {}),
                    "morale_escaped_actor_ids": (
                        sorted(self._morale.escaped_actor_ids) if self._morale else [])}

    def status(self) -> CombatStatus:
        if self._blocked_reason is not None:
            return CombatStatus.NEEDS_RULING
        if self._outcome is not None:
            return CombatStatus.TERMINAL
        if self._replacement is not None:
            return CombatStatus.NEEDS_PLAYER_INPUT
        if self._pending is not None:
            return self._pending.status
        # An initial caller must drive next_decision(); no automatic writes.
        return CombatStatus.READY

    def declared_action(self, actor_id: str) -> str | None:
        intent = self._declared.get(actor_id)
        return intent.action if intent else None

    def ammunition_snapshot(self) -> dict[tuple[str, str], int]:
        with self._lock:
            return dict(self._ammo)

    def _is_thrown(self, weapon_ref):
        check = getattr(self.provider, "is_thrown", None)
        return check(weapon_ref) if callable(check) else weapon_ref == "dagger"  # legacy synthetic harness

    def _thrown_item_exhausted(self, actor_id, weapon_ref):
        return self._is_thrown(weapon_ref) and self._ammo.get((actor_id, weapon_ref), 1) <= 0

    def _current_shot_facts(self, actor_id,target_id,weapon_ref):
        kwargs={}
        if self._movement_enabled:
            if self._reviewed_movement is not None:
                # Current HP and committed verified conditions, not whether
                # the target elected to hold or had a stationary declaration.
                immobile=(self._hp[target_id]<=0
                          or bool(self._condition_state and self._condition_state.named(target_id,"ASLEEP","DEAD"))
                          or self.effect_denial(target_id,"MOVE") is not None)
            else:
                immobile=(self._fixture_target_immobile(self._round,target_id)
                          if self._fixture_target_immobile is not None else None)
            kwargs={"target_immobile":immobile,"profile_ref":self.profile.profile_id}
        return shot_facts(self._missile_scene,self.spatial_provider,actor_id,target_id,
                          weapon_ref,self.provider,**kwargs)

    def _missile_eligible(self, actor_id: str, target_id: str) -> bool:
        intent = self._declared.get(actor_id)
        if self._is_dead(actor_id) or self._is_dead(target_id) or self._missile_scene is None or intent is None or self._ammo.get((actor_id, intent.weapon_ref), 0) <= 0:
            return False
        if self._engaging_opponents(actor_id):
            return False
        try:
            self._current_shot_facts(actor_id,target_id,intent.weapon_ref)
            return (self._observer_sees(actor_id,target_id)
                    and self.effect_denial(actor_id,"ATTACK_MISSILE",target_id) is None)
        except UnsupportedRule:
            return False

    def _phase(self, side: str, phase: Phase) -> None:
        if ((phase is Phase.MISSILE and self.profile.missile_enabled and self._missile_scene is None)
                or (phase is Phase.MAGIC and self.profile.magic_enabled and self.casting is None)):
            self._blocked_reason = f"{phase.value} enabled but its mechanics are not implemented"
            self._append(phase, "PHASE_CHECKPOINT", side, None,
                         {"status": "BLOCKED_UNIMPLEMENTED", "reason": self._blocked_reason})
            return
        if phase is Phase.MORALE:
            label = "SCENARIO_RULE_DISABLED" if not self.profile.morale_enabled else "NOT_DUE"
        elif phase in (Phase.MISSILE, Phase.MAGIC):
            label = ("READY_MISSILE" if phase is Phase.MISSILE and self._missile_scene else
                     "READY_MAGIC" if phase is Phase.MAGIC and self.casting is not None else "SCENARIO_RULE_DISABLED")
        elif phase is Phase.MOVEMENT:
            label = "STATIONARY_SCENARIO" if self.profile.stationary_fixture else "BLOCKED_UNIMPLEMENTED"
            if self._round_movement is not None:
                label = "READY_MOVEMENT"
            elif not self.profile.stationary_fixture:
                self._blocked_reason = "Movement rules not implemented"
        else:
            label = "READY_MELEE"
        self._append(phase, "PHASE_CHECKPOINT", side, None, {"status": label})

    def validate_round_intentions(self, supplied: tuple[AttackIntent, ...]) -> dict[str, AttackIntent]:
        """Shared non-mutating preflight, also used again by the scheduler."""
        if not isinstance(supplied, tuple) or any(not isinstance(x, AttackIntent) for x in supplied):
            raise UnsupportedRule("Typed immutable round intentions required")
        if len(supplied) != len(self._actors) or {x.actor_id for x in supplied} != set(self._actors):
            raise UnsupportedRule("Exactly one declaration per roster actor required")
        declared = {}
        for intent in supplied:
            actor = self._actors[intent.actor_id]
            if self._missile_scene is not None or self._managed_rounds:
                if (intent.provenance == "AGENT") != (actor.controller is not Controller.HUMAN):
                    raise UnsupportedRule("Intent provenance does not match actor controller")
                if intent.provenance == "INHERITED" and not self._managed_rounds:
                    previous = self._previous_declared.get(intent.actor_id)
                    if previous is None or replace(previous, provenance="INHERITED") != intent:
                        raise UnsupportedRule("Inherited intent differs from previous round")
            if self._hp[intent.actor_id] <= 0 and intent.action != "HOLD":
                raise UnsupportedRule("Dead actor must hold")
            if intent.action in MAGIC_ACTIONS:
                verified = self._magic_intent(actor, intent.action)
            elif intent.action == "ATTACK_MISSILE":
                if self._missile_scene is None:
                    raise UnsupportedRule("Missile scene not configured")
                verified = missile_intent(self.provider, actor, self.profile, intent.weapon_ref,
                                          inherent_delay_source=intent.inherent_delay_source)
                if self._ammo.get((intent.actor_id, intent.weapon_ref), 0) <= 0:
                    raise UnsupportedRule("No mock ammunition available")
                if self._managed_rounds and self._engaging_opponents(intent.actor_id, known_only=True):
                    raise UnsupportedRule("Combatant engaged in melee cannot make a missile attack")
            else:
                selected = (declared_actor(actor, intent.weapon_ref)
                            if (self._missile_scene is not None or self._managed_rounds) and intent.action == "ATTACK_MELEE" else actor)
                verified = melee_intent(self.provider, selected, self.profile, intent.action,
                                       inherent_delay_source=intent.inherent_delay_source)
            verified = replace(verified, provenance=intent.provenance, side_id=self.acts_for(intent.actor_id))
            if intent.action == "ATTACK_MELEE" and self._thrown_item_exhausted(intent.actor_id, intent.weapon_ref):
                raise UnsupportedRule("Thrown weapon no longer available")
            if intent.action not in NO_WEAPON:
                weapon = self.provider.weapon(verified.weapon_ref, self.profile)
                if not self._managed_rounds and self.dice.damage[intent.actor_id].sides != weapon.sides:
                    raise UnsupportedRule("Selected damage die does not match declared weapon")
            if verified != intent:
                raise UnsupportedRule("Declared attack does not match verified actor/equipment")
            self._check_light_declaration(actor, verified)
            declared[intent.actor_id] = verified
        return declared

    def pause_managed_round(self, reason: str, actor_id: str | None = None):
        """Retain the current checkpoint; never undo committed effects."""
        with self._lock:
            if not self._managed_rounds or self._blocked_reason:
                return
            self._blocked_reason = "Managed declaration requires a ruling"
            self._append(self._active_phase, "MANAGED_ROUND_PAUSED", None, actor_id,
                         {"reason": reason, "player_visible": False})

    @traced("actor_id", "weapon_ref")
    def equip_player_weapon(self, *, actor_id: str, weapon_ref: str) -> str:
        """Zero-time equipment commit at the managed declaration boundary.

        The trusted session binds actor_id to the authorised human/utterance.
        Equipping is not an attack: range, ammunition for a shot, movement and
        the action ledger are still checked by the existing attack pipeline.
        """
        with self._lock:
            if not self.awaiting_round_declaration():
                raise CombatError("Weapon switching requires a declaration boundary")
            actor = self._actors.get(actor_id)
            if (actor is None or actor.side_id != self._party
                    or actor.origin is not Origin.CHARACTER or actor.controller is not Controller.HUMAN
                    or not self.can_declare(actor_id)):
                raise CombatError("Weapon switch actor not authorised")
            try:
                selected = declared_actor(actor, weapon_ref)
                item = next(i for i in actor.equipped_items if i.item_ref == weapon_ref)
                if not (self.profile.fixture_loadout_confirmed
                        or item.verification.startswith("OWNER_APPROVED")):
                    raise UnsupportedRule("Unverified equipment")
                rule = resolve_wielded_weapon(self.provider, selected, self.profile)
                validate_shield(actor, rule.hands_required, self.provider)
                if self._thrown_item_exhausted(actor_id, weapon_ref):
                    raise UnsupportedRule("Thrown weapon no longer available")
                if self._lighting is not None:
                    lights = self._lighting.ledger.hands_used_by_lights(actor_id)
                    if lights:
                        # COMBAT-014: use the same prospective hands calculation
                        # as combat planning; the old weapon is already put away.
                        # Preserve the restriction, but explain a real hand conflict
                        # to the authorised player rather than claiming no authority.
                        hands = self.weapon_hands_facts(actor_id, weapon_ref)
                        if hands is None:
                            raise WeaponSwitchRefusal("WEAPON_SWITCH_HANDS_UNVERIFIED",
                                f"I couldn't verify the hands needed to wield the {item.label} while "
                                f"{actor.display_name} is carrying a light.")
                        if not hands["fits_now"]:
                            carried = ", ".join(s.label for s in self._lighting.ledger.held_by(actor_id))
                            needs = "both hands" if hands["hands_needed"] == 2 else "a free hand"
                            raise WeaponSwitchRefusal("HANDS_OCCUPIED_BY_LIGHT",
                                f"{actor.display_name} needs {needs} to wield the {item.label} "
                                f"and is carrying: {carried}. Free the required hand before switching, for example by putting down the light.")
                if self._wielded_refs[actor_id] == weapon_ref:
                    return item.label
                damage = dict(self.dice.damage)
                die = damage[actor_id]
                if die.sides != rule.sides:
                    damage[actor_id] = Die(f"fixture-{actor_id}-{weapon_ref}-d{rule.sides}",
                                           rule.sides, die.colour)
                dice = replace(self.dice, damage=damage)
            except WeaponSwitchRefusal:
                raise
            except (UnsupportedRule, ValueError, StopIteration, KeyError):
                raise CombatError("Weapon is not carried or eligible") from None
            previous = self._wielded_refs[actor_id]
            before = self._version
            self.dice = dice
            self._wielded_refs[actor_id] = weapon_ref
            self._version += 1
            self._append(Phase.PRE_INITIATIVE, "WEAPON_EQUIPPED", actor.side_id, actor_id,
                         {"previous_weapon_ref": previous, "weapon_ref": weapon_ref,
                          "consumed_action": False, "time_cost_seconds": 0, "player_visible": False},
                         before=before)
            return item.label

    def standing_order_for(self, actor_id):
        """Trusted tactical projection of the current, not last-round, mandate."""
        with self._lock:
            actor=self._actors[actor_id]
            return self._standing_orders.get(actor.source_ref)

    def set_standing_orders(self, *, commander_actor_id, npc_actor_id, orders):
        """Trusted DM/Bookkeeper boundary, not an HTTP or model-call capability.

        Caller must bind commander_actor_id to the authenticated character.
        No model-supplied authority or action/initiative commit is accepted.
        """
        with self._lock:
            if not self.awaiting_round_declaration():
                raise CombatError("Standing order change requires a declaration boundary")
            commander=self._actors.get(commander_actor_id)
            npc=self._actors.get(npc_actor_id)
            if (commander is None or npc is None or commander.side_id!=self._party
                    or npc.side_id!=self._party or commander.controller is not Controller.HUMAN
                    or commander.origin is not Origin.CHARACTER
                    or npc.controller is not Controller.AGENT or npc.commanding_pc_ref!=commander.source_ref
                    or not self.can_declare(commander_actor_id) or not self.can_declare(npc_actor_id)):
                raise CombatError("Standing order commander not authorised")
            if orders is not None and (not isinstance(orders,str) or not orders.strip() or len(orders)>1000):
                raise CombatError("Invalid standing orders")
            self._standing_orders[npc.source_ref]=orders

    def standing_orders_for_bookkeeper(self):
        """Export immutable source-keyed state for the continuity owner."""
        with self._lock:
            return tuple((a.source_ref,a.commanding_pc_ref,self._standing_orders[a.source_ref])
                         for a in self.definition.party.members if a.commanding_pc_ref is not None)

    def awaiting_round_declaration(self) -> bool:
        return (self._managed_rounds and not self._round_started and self._accepted_intentions is None
                and self._blocked_reason is None and self._outcome is None)

    def can_declare(self, actor_id: str) -> bool:
        actor = self._actors[actor_id]
        if (self._hp[actor_id] <= 0 or
                (self._morale and actor_id in self._morale.escaped_actor_ids) or
                (self._opening and actor.side_id != self.surprise.surprising_side_id)):
            return False
        return not (self._condition_state and self._condition_state.named(actor_id, "ASLEEP", "CONTROLLED", "DEAD")
                    or self._incapacitated_by_effect(actor_id))

    @traced("actor_id","action","weapon_ref","delay_source","provenance")
    def preflight_attack(self, actor_id: str, action: str, weapon_ref: str | None,
                         *, delay_source: str | None = None, provenance: str = "EXPLICIT"):
        """Resolve exact fixture equipment and rules, not model-supplied dice."""
        actor = self._actors[actor_id]
        if action == "HOLD":
            if weapon_ref is not None or delay_source is not None:
                raise UnsupportedRule("Hold cannot specify weapon or delay")
            return replace(melee_intent(self.provider, actor, self.profile, action), provenance=provenance,
                           side_id=self.acts_for(actor_id))
        if not self.can_declare(actor_id):
            raise UnsupportedRule("Actor cannot declare an attack")
        if action in MAGIC_ACTIONS:         # what the spell itself needs is checked with its details (casting.check)
            if weapon_ref is not None or delay_source is not None:
                raise UnsupportedRule("A spell names no weapon or delay")
            intent = self._magic_intent(actor, action)
            self._check_light_declaration(actor, intent)
            return replace(intent, provenance=provenance)
        denied = self.effect_denial(actor_id, action)
        if denied is not None:
            raise UnsupportedRule(f"{denied.label}: {denied.passage}")
        if (self._modifier_required and not self._batch_modifier_enabled and weapon_ref != actor.selected_weapon_ref
                and not (self._reviewed_movement is not None and action=="ATTACK_MISSILE"
                         and actor.origin is Origin.CHARACTER)):
            raise UnsupportedRule("Reviewed modifier fixture does not yet support weapon switching")
        if action == "ATTACK_MISSILE":
            if self._missile_scene is None:
                raise UnsupportedRule("No authored missile scene")
            intent = missile_intent(self.provider, actor, self.profile, weapon_ref,
                                   inherent_delay_source=delay_source)
            if self._ammo.get((actor_id, weapon_ref), 0) <= 0:
                raise UnsupportedRule("No mock ammunition available")
            if self._engaging_opponents(actor_id, known_only=True):
                raise UnsupportedRule("Combatant engaged in melee cannot make a missile attack")
        elif action == "ATTACK_MELEE":
            if self._thrown_item_exhausted(actor_id, weapon_ref):
                raise UnsupportedRule("Thrown weapon no longer available")
            intent = melee_intent(self.provider, declared_actor(actor, weapon_ref), self.profile, action,
                                  inherent_delay_source=delay_source)
            self.provider.strength_modifier(actor, "MELEE_TO_HIT")
            self.provider.strength_modifier(actor, "MELEE_DAMAGE")
        else:
            raise UnsupportedRule("Unsupported declared action")
        self._check_light_declaration(actor, intent)
        return replace(intent, provenance=provenance, side_id=self.acts_for(actor_id))

    def actor_observes(self, actor_id, target_id):
        """Single observer's current verified perception, never its own location.

        Geometric line of sight AND, when the encounter models light (DES-018.2.3), this observer's own sight of the
        target (light, daylight or infravision): an ally or opponent standing in the dark is not observed by someone
        who cannot see it. Unlit encounters are unchanged. Unknown or blocked observations are never admitted.
        """
        if actor_id == target_id:
            return False
        actor, target = self._actors[actor_id], self._actors[target_id]
        if actor.side_id == self._party and target.side_id != actor.side_id and not target.publicly_visible:
            return False
        fled = self._morale.escaped_actor_ids if self._morale else ()
        return (not self._is_dead(actor_id) and actor_id not in fled
                and not self._verified_unable_to_observe(actor_id)
                and self.spatial_provider.get_facts(actor_id,target_id).has_line_of_sight is True
                and self._observer_sees(actor_id, target_id))

    def side_observes(self, actor_id, target_id):
        """Shared current observations of the actor's own side, no plans.

        The party shares *observations* of allies as well as opponents.
        A target may not report its own position by merely being on the roster.
        Keep the existing hostile own-side scope pending collective awareness.
        """
        side = self.acts_for(actor_id)
        if side == self.acts_for(target_id) and side != self._party:
            return self.actor_observes(actor_id,target_id)
        return any(self.actor_observes(i,target_id) for i in self._lookouts(actor_id))

    def _verified_unable_to_observe(self, actor_id):
        return bool(self._condition_state is not None and self._condition_state.named(actor_id,"ASLEEP","DEAD")
                    or self.effect_denial(actor_id,"OBSERVE") is not None)

    @traced("intent","prospective")
    def legal_intent_targets(self, intent: AttackIntent, *, prospective=False) -> tuple[str, ...]:
        if intent.action in NO_WEAPON:
            return ()
        actor = self._actors[intent.actor_id]
        result = []
        for target in self.definition.members:
            ident = target.encounter_actor_id
            if (not self.may_fight(intent.actor_id, ident) or self._is_dead(ident)
                    or (self._morale and ident in self._morale.escaped_actor_ids)
                    or ((actor.controller is Controller.HUMAN or
                         (self._movement_enabled and actor.side_id==self._party)) and not self._player_visible(target))):
                continue
            try:
                if self.effect_denial(intent.actor_id,intent.action,ident) is not None:
                    continue
                if prospective and self._movement_enabled and actor.controller is Controller.AGENT:
                    if not self.side_observes(intent.actor_id,ident):
                        continue
                    if not self._side_sees(intent.actor_id,ident):
                        continue
                if not (prospective and self._movement_enabled):
                    if intent.action == "ATTACK_MELEE":
                        if not self._melee_eligible(intent.actor_id, ident):
                            continue
                    else:
                        self._current_shot_facts(intent.actor_id,ident,intent.weapon_ref)
                        if not self._observer_sees(intent.actor_id,ident):
                            continue
                ac, _ = self.defence_against(target, intent.actor_id, intent.action)
                self.provider.attack_target(actor, ac)
            except UnsupportedRule:
                continue
            result.append(ident)
        return tuple(result)

    def current_movement_grants(self):
        from aidm.movement import MovementAllowance
        if not self._movement_enabled or not callable(self._movement_allowances):
            return ()
        if self._grant_snapshot is not None and self._grant_snapshot[0]==self._round:
            return self._grant_snapshot[1]
        grants=self._movement_allowances(self._round)
        if (not isinstance(grants,tuple) or any(not isinstance(g,MovementAllowance)
                or g.actor_id not in self._actors or g.round_index!=self._round
                or g.profile_ref!=self.profile.profile_id for g in grants)
                or len({g.actor_id for g in grants})!=len(grants)
                or (self._reviewed_movement is not None and
                    (set(g.actor_id for g in grants)!=set(self._actors)
                     or any(g.state_version!=self._version for g in grants)))):
            raise CombatError("Invalid current movement authority")
        self._grant_snapshot=(self._round,grants)
        return grants

    @traced("actor_id","eligible","require_los")
    def nearest_target(self, actor_id, eligible, *, require_los=True):
        """Stable roster-order ties, current version, centre distance."""
        if not eligible: return None
        version=self.spatial_provider.snapshot().graph_snapshot_version
        try:
            read=(self.spatial_provider.get_facts if self.definition.battleground.computed_scene is not None
                  else self.spatial_provider.get_relation)
            ranked=[]
            for a in self.definition.members:
                t=a.encounter_actor_id
                if (t in eligible and a.side_id!=self._actors[actor_id].side_id and not self.at_peace(actor_id,t)
                        and not self._is_dead(t)
                        and not (self._morale and t in self._morale.escaped_actor_ids)):
                    if not self._side_sees(actor_id,t):
                        continue
                    fact=read(actor_id,t,expected_version=version)
                    if fact.has_line_of_sight is True or (not require_los and self.side_observes(actor_id,t)):
                        ranked.append((fact.distance_ft,t))
            return min(ranked,key=lambda r:r[0])[1] if ranked else None
        except SpatialError:
            return None

    def _refresh_dead_occupancy(self):
        # Exact approved persisted rule projection; legacy profile unchanged.
        policy=self._dead_occupancy_policy
        if policy is not None and not policy["block_movement"] and not policy["block_los"]:
            dead=frozenset(k for k in self._actors if self._is_dead(k))
            version=self.spatial_provider.snapshot().graph_snapshot_version
            self.spatial_provider.refresh_nonblocking(dead,expected_version=version)

    def _fallen_target_fallback(self, actor_id):
        # DES-004.3.11: a named target that is dead OR has withdrawn from the
        # fight is released for an ordinary (not target-only) order.
        preferred=self._accepted_targets.get(actor_id)
        return (self._movement_enabled and preferred in self._actors
                and actor_id not in self._target_only
                and (self._is_dead(preferred)
                     or bool(self._morale and preferred in self._morale.escaped_actor_ids)))

    def _strict_melee_target(self, actor_id, fled):
        preferred=self._accepted_targets.get(actor_id)
        # Movement approach and reserved defenders only (DES-004.3.11): a
        # named target that is still in the fight remains the approach/defence
        # preference. At the ATTACK checkpoint it is no longer binding once
        # unavailable (see _reassess_named_attack); only target-only is.
        if preferred in self._actors:
            if self._fallen_target_fallback(actor_id):
                return None
            return preferred
        return None

    # ------------------------------------------------------------------
    # DES-004.3.11 — intra-round target reassessment (attack checkpoint)
    # ------------------------------------------------------------------
    def pending_replacement(self) -> ReplacementRequest | None:
        with self._lock:
            return self._replacement

    def _unavailable_reason(self, target_id, fled, melee, actor_id=None):
        if self._is_dead(target_id):
            return "TARGET_DEFEATED"
        if target_id in fled:
            return "TARGET_WITHDRAWN"
        if actor_id is not None and not self.may_fight(actor_id, target_id):
            return "TARGET_NO_LONGER_AN_OPPONENT"           # the influence that set them against each other has ended
        if (actor_id is not None and self._lighting is not None and self._geometry_allows(actor_id, target_id, melee)
                and not self._observer_sees(actor_id, target_id)):
            return "TARGET_NOT_VISIBLE"
        if (actor_id is not None and self._geometry_allows(actor_id, target_id, melee)
                and self.effect_denial(actor_id, "ATTACK_MELEE" if melee else "ATTACK_MISSILE", target_id)):
            return "TARGET_PROTECTED_BY_EFFECT"
        return "TARGET_NOT_IN_CONTACT" if melee else "TARGET_NOT_IN_RANGE_OR_SIGHT"

    def _ranked_alternatives(self, actor_id, candidates):
        """Nearest first by current-graph centre distance; equal distance by
        encounter order (ADR-004-03A). None when a fact cannot be read."""
        try:
            version=self.spatial_provider.snapshot().graph_snapshot_version
            read=(self.spatial_provider.get_facts if self.definition.battleground.computed_scene is not None
                  else self.spatial_provider.get_relation)
            order={a.encounter_actor_id:i for i,a in enumerate(self.definition.members)}
            ranked=[]
            for t in candidates:
                fact=read(actor_id,t,expected_version=version)
                if fact.has_line_of_sight is True:
                    ranked.append((fact.distance_ft,order[t],t))
            ranked.sort()
            return tuple((t,d) for d,_,t in ranked)
        except SpatialError:
            return None

    def _attack_visible(self, *ids):
        return all(self._player_visible(self._actors[i]) for i in ids)

    @staticmethod
    def _unavailable_text(reason):
        return {"TARGET_DEFEATED":"has fallen","TARGET_WITHDRAWN":"has withdrawn",
                "TARGET_NOT_IN_CONTACT":"is no longer in reach",
                "TARGET_NOT_IN_RANGE_OR_SIGHT":"can no longer be targeted",
                "TARGET_PROTECTED_BY_EFFECT":"cannot be attacked now",
                "TARGET_NO_LONGER_AN_OPPONENT":"is no longer an opponent",
                "TARGET_NOT_VISIBLE":"can no longer be seen"}[reason]

    def _why_unavailable(self, actor_id, named, reason):
        """One clause for the players: why the named target is given up. Magic that guards it is called by its name."""
        action="ATTACK_MELEE" if self._active_phase is Phase.MELEE else "ATTACK_MISSILE"
        guarded=self.guarded_text(actor_id,named,action) if reason=="TARGET_PROTECTED_BY_EFFECT" else None
        return guarded or (f"{self._actors[actor_id].display_name}'s target {self._actors[named].display_name} "
                           f"{self._unavailable_text(reason)}")

    def _missile_checks(self, actor_id):
        """Why each living opponent cannot be shot now (private diagnostics only).

        A shot that cannot be verified is simply not eligible, exactly as in the
        eligibility test; this records the engine's stated reason for a reviewer.
        """
        weapon=self._declared[actor_id].weapon_ref
        rows=[]
        for target in self.definition.members:
            ident=target.encounter_actor_id
            if not self.may_fight(actor_id,ident) or self._is_dead(ident):
                continue
            if self._ammo.get((actor_id,weapon),0)<=0:
                why="OUT_OF_AMMUNITION"
            else:
                try:
                    self._current_shot_facts(actor_id,ident,weapon)
                    why="ELIGIBLE"
                except UnsupportedRule as exc:
                    why=str(exc)[:120]
            rows.append({"target":ident,"why":why})
        return rows

    def _lose_attack(self, actor_id, named, melee, reason, policy):
        """The declared attack is lost: logged, never prompted, never moved.

        Event kinds and reason codes are the established ones, so existing
        consumers (planner outcome, public log, UAT) are unchanged.
        """
        actor=self._actors[actor_id]
        visible=self._player_visible(actor)
        fallback=self._fallen_target_fallback(actor_id)
        if not melee:
            self._append(Phase.MISSILE,"NO_LEGAL_MISSILE_TARGET",actor.side_id,actor_id,
                {"dice_consumed":False,"ammo_spent":False,
                 "reason":"FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT" if fallback else "DECLARED_TARGET_UNAVAILABLE",
                 "policy":policy,"private_unavailable_reason":reason,"private_target_preference":named,
                 "private_candidate_checks":self._missile_checks(actor_id)},
                (f"{actor.display_name} has no legal missile target"
                 + (" (no eligible replacement)" if fallback else " (declared target unavailable)"))
                if visible else None)
            return "SKIP",(),None
        candidates=self.legal_intent_targets(self._declared[actor_id],prospective=True)
        if named in candidates:
            candidates=(named,)
        facts=tuple(self.spatial_provider.get_facts(actor_id,t) for t in candidates)
        if any(f.melee_eligible is None or (f.melee_eligible and f.has_line_of_sight is None) for f in facts):
            self._blocked_reason="Unknown post-movement melee eligibility"
            return "PAUSE",(),None
        code=("NO_CURRENT_ELIGIBLE_CONTACT" if named is None else
              "FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT" if fallback else "DECLARED_TARGET_NOT_IN_CONTACT")
        held_off=self._held_off_from(actor_id)
        self._append(Phase.MELEE,"NO_LEGAL_MELEE_TARGET",actor.side_id,actor_id,
            {"dice_consumed":False,"reason":code,
             "policy":policy,"private_unavailable_reason":reason,
             "private_target_preference":named,
             "private_graph_version":self.spatial_provider.snapshot().graph_snapshot_version,
             "private_candidate_facts":[{"target":t,"distance_ft":f.distance_ft,
                 "contact":f.melee_eligible,"los":f.has_line_of_sight}
                 for t,f in zip(candidates,facts)], **self._held_off_record(held_off)},
            (self._kept_from(actor_id,held_off) if held_off else f"{actor.display_name} has no legal melee target"
             + (" (declared target unavailable)" if named is not None and not fallback
                else " (no eligible contact)"))
            if visible else None)
        return "SKIP",(),None

    def _held_off_record(self, held_off) -> dict:
        """For the referee: whom an effect protected from this combatant, and by which sentence of its rule."""
        return {"private_held_off": [{"target_id": t, "name": self.effects.name_of(d.effect_id), "effect_id": d.effect_id,
                                      "passage": d.passage} for t, d in held_off]} if held_off else {}

    def _request_replacement(self, actor_id, named, reason, ranked):
        actor=self._actors[actor_id]
        phase=self._active_phase
        token=f"{self.session_id}:r{self._round}:v{self._version}:s{len(self._events)}:replace:{actor_id}"
        self._replacement=ReplacementRequest(self.session_id,self.definition.encounter_id,actor_id,
            actor.side_id,self._round,self._version,token,phase.value,named,reason,tuple(ranked))
        # The same actor is revisited, at the same cursor, once answered.
        self._queue_index-=1
        names=", ".join(f"{self._actors[t].display_name} ({round(d,1):g} ft)" for t,d in ranked)
        self._append(phase,"REPLACEMENT_TARGET_REQUIRED",actor.side_id,actor_id,
            {"phase":phase.value,"original_target_id":named,"reason":reason,
             "candidates":[{"target_id":t,"distance_ft":d} for t,d in ranked],
             "decision_token":token,"dice_consumed":False,"ammo_spent":False,
             "paused_at":{"round":self._round,"phase":phase.value,"actor_id":actor_id,
                          "queue_index":self._queue_index}},
            f"{self._why_unavailable(actor_id,named,reason)}. "
            f"Replacement targets: {names}" if self._attack_visible(actor_id,named,*(t for t,_ in ranked)) else None)

    def _reassess_named_attack(self, actor_id, named, eligible, fled):
        """Shared melee/missile policy at the attack checkpoint.

        Returns (verdict, eligible, resolved): verdict PROCEED, SKIP (attack
        lost, already logged) or PAUSE. Pure geometry/eligibility: no dice, no
        movement, no model call, no change of weapon/initiative/declaration.
        """
        actor=self._actors[actor_id]
        phase=self._active_phase
        melee=phase is Phase.MELEE
        if named in eligible:
            return "PROCEED",(named,),None            # original intention preserved
        if melee and not (self._is_dead(named) or named in fled):
            # The named target is still in the fight but its contact cannot be
            # read: that is unknown, not "unavailable". Fail closed as before.
            try:
                fact=self.spatial_provider.get_facts(actor_id,named)
                unknown=fact.melee_eligible is None or (fact.melee_eligible and fact.has_line_of_sight is None)
            except SpatialError:
                unknown=True
            if unknown:
                self._blocked_reason="Unknown post-movement melee eligibility"
                return "PAUSE",eligible,None
        reason=self._unavailable_reason(named,fled,melee,actor_id)
        if actor_id in self._target_only:
            return self._lose_attack(actor_id,named,melee,reason,"TARGET_ONLY_FORFEIT")
        legal=set(self.legal_intent_targets(self._declared[actor_id]))
        candidates=tuple(t for t in eligible if t in legal)
        if not candidates:
            if eligible:
                # Opponents are reachable but none has a verified attack
                # reference: a rules problem, not a lost attack. Fail closed.
                self.pause_managed_round("NO_VERIFIED_CURRENT_TARGET",actor_id)
                return "PAUSE",eligible,None
            return self._lose_attack(actor_id,named,melee,reason,"NO_ELIGIBLE_ALTERNATIVE")
        ranked=self._ranked_alternatives(actor_id,candidates)
        if ranked is None:
            self.pause_managed_round("NO_VERIFIED_CURRENT_TARGET",actor_id)
            return "PAUSE",eligible,None
        if not ranked:
            return self._lose_attack(actor_id,named,melee,reason,"NO_ELIGIBLE_ALTERNATIVE")
        if actor.controller is Controller.HUMAN:
            key=(self._round,actor_id,phase.value)
            chosen=self._replacement_choices.pop(key,None)
            if chosen is not None:
                kind,target=chosen
                if kind=="FORFEIT":
                    visible=self._attack_visible(actor_id)
                    self._append(phase,"ATTACK_FORFEITED",actor.side_id,actor_id,
                        {"reason":"PLAYER_CHOSE_FORFEIT","original_target_id":named,
                         "candidates":[t for t,_ in ranked],"dice_consumed":False,"ammo_spent":False},
                        f"{actor.display_name} forfeits the attack" if visible else None)
                    return "SKIP",(),None
                if target in {t for t,_ in ranked}:
                    return "PROCEED",(target,),target
            self._request_replacement(actor_id,named,reason,ranked)
            return "PAUSE",eligible,None
        replacement=ranked[0][0]
        self._append(phase,"TARGET_REASSESSED",actor.side_id,actor_id,
            {"phase":phase.value,"policy":"NEAREST_ELIGIBLE_LIVING_OPPONENT",
             "tie_break":"ENCOUNTER_ORDER","original_target_id":named,
             "replacement_target_id":replacement,"reason":reason,"target_only":False,
             "candidates":[{"target_id":t,"distance_ft":d} for t,d in ranked],
             "graph_version":self.spatial_provider.snapshot().graph_snapshot_version,
             "dice_consumed":False,"ammo_spent":False,"model_call":False},
            f"{self._why_unavailable(actor_id,named,reason)}; "
            f"{actor.display_name} turns on {self._actors[replacement].display_name}"
            if self._attack_visible(actor_id,named,replacement) else None)
        return "PROCEED",(replacement,),replacement

    def resolve_replacement(self, *, command_id, token, actor_id, choice, target_id=None,
                            original_player_text="", correlation_id=None):
        """Apply the player's answer to the pending replacement decision.

        choice: TARGET (with target_id), NEAREST or FORFEIT. Validated against
        the candidates the engine itself offered; consumes no dice and changes
        no HP. A repeat (same command id, stale token, no pending decision) is
        rejected without any effect.
        """
        with self._lock:
            request=self._replacement
            if request is None or self._blocked_reason or self._outcome:
                raise CombatError("No pending replacement-target decision")
            if not isinstance(command_id,str) or re.fullmatch(r"[A-Za-z0-9][\w.:-]{0,127}",command_id) is None:
                raise CombatError("Invalid command identifier")
            if command_id in self._processed_ids:
                raise CombatError("Duplicate command")
            if token!=request.token or actor_id!=request.actor_id:
                raise CombatError("Wrong actor or stale replacement token")
            ids=tuple(t for t,_ in request.candidates)
            if choice=="NEAREST":
                selected=ids[0]
            elif choice=="TARGET":
                if target_id not in ids:
                    raise CombatError("Not an eligible replacement target")
                selected=target_id
            elif choice=="FORFEIT":
                selected=None
            else:
                raise CombatError("Unsupported replacement choice")
            actor=self._actors[request.actor_id]
            before=self._version
            self._version+=1
            self._processed_ids.add(command_id)
            self._replacement=None
            self._replacement_choices[(request.round_index,request.actor_id,request.phase)]=(
                ("FORFEIT",None) if selected is None else ("TARGET",selected))
            self._append(Phase(request.phase),"REPLACEMENT_TARGET_RESOLVED",actor.side_id,actor.encounter_actor_id,
                {"command_id":command_id,"choice":choice,"selected_target_id":selected,
                 "original_target_id":request.original_target_id,"candidates":list(ids),
                 "decision_token":request.token,"dice_consumed":False,
                 "private_original_player_text":original_player_text,
                 "private_correlation_id":correlation_id or command_id},
                (f"{actor.display_name} chooses {self._actors[selected].display_name} instead of "
                 f"{self._actors[request.original_target_id].display_name}"
                 if selected is not None and self._attack_visible(actor.encounter_actor_id,selected,request.original_target_id)
                 else None),before=before)
            return {"kind":"REPLACEMENT_RESOLVED","choice":choice,"target_id":selected,"version":self._version}

    def _engaged(self, actor_id):
        fled=self._morale.escaped_actor_ids if self._morale else ()
        return any(self.fighting(actor_id,t.encounter_actor_id) and not self._is_dead(t.encounter_actor_id)
                   and t.encounter_actor_id not in fled
                   and self._melee_contact(actor_id,t.encounter_actor_id)
                   for t in self.definition.members)

    @traced("move","intent","grants")
    def preflight_move(self, move, intent, grants):
        from aidm.movement import MoveIntent
        if (not self._movement_enabled or not isinstance(move,MoveIntent)
                or move.actor_id!=intent.actor_id or not self.can_declare(move.actor_id)):
            raise CombatError("Movement not entitled")
        if self.effect_denial(move.actor_id,"MOVE") is not None:
            raise CombatError("An active effect prevents movement")
        if move.maneuver=="RETREAT" and intent.action!="HOLD":
            raise CombatError("Retreat cannot attack")
        if intent.action in MAGIC_ACTIONS:
            raise CombatError("Casting or releasing a spell allows no movement")
        if move.maneuver=="DEFEND_POSITION" and intent.action!="ATTACK_MELEE":
            raise CombatError("Defend position requires normal melee allowance")
        version=self.spatial_provider.snapshot().graph_snapshot_version
        if move.coordinated and (self._actors[move.actor_id].controller is not Controller.AGENT
                or self._actors[move.actor_id].side_id==self._party):
            raise CombatError("Collective movement requires hostile autonomous authority")
        if move.contact_arc_degrees is not None and (intent.action!="ATTACK_MELEE"
                or move.approach_target not in self.legal_intent_targets(intent)
                or not self._engaged(move.actor_id)):
            raise CombatError("Contact arc requires a current legal melee opponent")
        receipt=self.spatial_provider.preview_move(move,grants,expected_version=version,round_index=self._round)
        if (move.maneuver=="NORMAL" and move.contact_arc_degrees is None and (receipt.actual_feet>0 or move.coordinated and (move.waypoints or move.destination!=receipt.origin)) and self._engaged(move.actor_id)):
            raise CombatError("Normal movement cannot disengage from melee")
        return receipt

    @traced("supplied","targets","original_text","moves","tactical_reasons","target_only","spells")
    def accept_managed_round(self, supplied, targets, *, original_text, correlation_id, moves=(), tactical_reasons=None, target_only=frozenset(), light_commands=(), light_dropped=(), spells=()):
        """Freeze complete validated plan. No initiative or mechanics here.

        `light_commands` are the light handling that AUTONOMOUS combatants proposed in this plan and Python already
        previewed (DES-018.2.3). They are carried out here, at the declaration boundary, AFTER every declared attack has
        been validated and BEFORE the plan is frozen: a light that goes out can never invalidate a declaration that was
        accepted a moment earlier, and a plan that fails any check leaves the light state exactly as it was.
        `light_dropped` are commands the planner left out on its last permitted attempt (as (proposal, code, message));
        they are only recorded, privately, so a reviewer can see what a combatant wanted and why it did not happen.
        `spells` holds the typed details of every declared CAST or RELEASE (DES-001.4.2). They are checked in full here;
        no spell is spent and no die is rolled before the magic phase.
        """
        with self._lock:
            if not self.awaiting_round_declaration():
                raise CombatError("Not at a fresh declaration boundary")
            declared = self.validate_round_intentions(supplied)
            if set(targets) != set(declared):
                raise UnsupportedRule("Complete target preferences required")
            if (not isinstance(target_only,frozenset) or
                    any(i not in declared or targets[i] not in self._actors or
                        declared[i].action=="HOLD" for i in target_only) or
                    (target_only and not self._movement_enabled)):
                raise UnsupportedRule("Invalid strict target policy")
            from aidm.movement import MoveIntent
            if (not isinstance(moves,tuple) or (moves and not self._movement_enabled)
                    or any(not isinstance(m,MoveIntent) for m in moves)
                    or len({m.actor_id for m in moves})!=len(moves)
                    or any(m.actor_id not in declared for m in moves)):
                raise CombatError("Invalid movement declarations")
            tactics={} if tactical_reasons is None else tactical_reasons
            if (not isinstance(tactics,dict) or any(k not in declared or
                    self._actors[k].controller is not Controller.AGENT or
                    not isinstance(v,str) or not v.strip() or len(v)>240 for k,v in tactics.items())):
                raise CombatError("Invalid autonomous tactical rationale")
            grants=self.current_movement_grants()
            move_by_actor={m.actor_id:m for m in moves}
            for move in moves:
                self.preflight_move(move,declared[move.actor_id],grants)
            selected = dict(self.dice.damage)
            wielded = dict(self._wielded_refs)
            spell_orders = self._accept_spells(spells, declared, targets)
            for ident, intent in declared.items():
                if not self.can_declare(ident) and intent.action != "HOLD":
                    raise UnsupportedRule("Actor is not entitled to act")
                if intent.action in MAGIC_ACTIONS:
                    continue
                if intent.action == "HOLD":
                    if targets[ident] is not None:
                        raise UnsupportedRule("Hold cannot have target")
                    continue
                if intent != self.preflight_attack(ident, intent.action, intent.weapon_ref,
                        delay_source=intent.inherent_delay_source, provenance=intent.provenance):
                    raise UnsupportedRule("Intent changed during preflight")
                legal = self.legal_intent_targets(intent,prospective=ident in move_by_actor or (
                    self._movement_enabled and intent.action=="ATTACK_MELEE" and targets[ident] is None))
                preference = targets[ident]
                if not legal or (preference is not None and preference not in legal and not (
                        intent.provenance == "INHERITED" and ident not in target_only and preference in self._actors
                        and self._actors[preference].side_id != intent.side_id
                        and self._is_dead(preference))):
                    raise UnsupportedRule("No legal declared attack target")
                wielded[ident] = intent.weapon_ref
                rule = self.provider.weapon(intent.weapon_ref, self.profile)
                if selected[ident].sides != rule.sides:
                    # Authorised virtual fixture die, derived only from the
                    # validated weapon definition, never a model-supplied die.
                    selected[ident] = Die(f"fixture-{ident}-{intent.weapon_ref}-d{rule.sides}",
                                          rule.sides, selected[ident].colour)
            if light_commands or light_dropped:
                self._commit_autonomous_lights(light_commands, declared, light_dropped)
            self.dice = replace(self._fixture_dice, damage=selected)
            self._wielded_refs = wielded
            self._accepted_intentions = tuple(declared.values())
            self._accepted_targets = dict(targets)
            self._accepted_spells = spell_orders
            # Whom a creature under somebody's influence fights is its own considered choice: never the nearest instead.
            self._target_only = target_only | {i for i in declared if targets[i] is not None and self.influence_on(i)}
            self._accepted_tactics = dict(tactics)
            self._collective_assessments.update(self._pending_collective_assessments)
            self._pending_collective_assessments.clear()
            self._accepted_moves = moves
            self._accepted_grants = grants
            self._accepted_text = original_text
            self._accepted_correlation = correlation_id
            self._lighting_begin_rounds()

    def _setup_round(self) -> None:
        if self._round_started:
            return
        self._lighting_begin_rounds()
        if self._round_intentions is not None:
            try:
                supplied = self._round_intentions(self._round)
                declared = self.validate_round_intentions(supplied)
                self._declared = declared
                if self._missile_scene is not None or self._managed_rounds:
                    self._append(Phase.PRE_INITIATIVE, "ROUND_INTENTIONS_ACCEPTED", None, None,
                                 {"intents": [dict(asdict(i), controller=self._actors[i.actor_id].controller.value,
                                                   target_preference=self._accepted_targets.get(i.actor_id),
                                                   **({"tactical_reason":self._accepted_tactics.get(i.actor_id),
                                                       "target_only":i.actor_id in self._target_only} if self._movement_enabled else {}))
                                              for i in declared.values()], "player_visible": False,
                                  "private_original_player_text": self._accepted_text,
                                  "private_correlation_id": self._accepted_correlation,
                                  **({"movement_intentions":[asdict(m) for m in self._accepted_moves]}
                                     if self._movement_enabled else {}),
                                  **({"spell_orders": [asdict(o) for o in self._accepted_spells.values()]}
                                     if self._accepted_spells else {})})
            except (UnsupportedRule, TypeError, ValueError) as exc:
                self._blocked_reason = (str(exc) if isinstance(exc, UnsupportedRule)
                                        else "Invalid pre-initiative round intentions")
                self._append(Phase.PRE_INITIATIVE, "ROUND_INTENTIONS_REJECTED", None, None,
                             {"status": "BLOCKED", "reason": self._blocked_reason})
                self._round_started = True
                return
        # Fixture plans are checked against the existing graph before rolling.
        if self._round_movement is not None:
            try:
                moves,grants=self._round_movement(self._round)
                from aidm.movement import MoveIntent
                if (not isinstance(moves,tuple) or any(not isinstance(m,MoveIntent) for m in moves)
                        or len({m.actor_id for m in moves})!=len(moves)):
                    raise CombatError("Invalid movement declarations")
                for move in moves:
                    if move.actor_id not in self._declared:
                        raise CombatError("Unknown movement actor")
                    if self.effect_denial(move.actor_id,"MOVE") is not None:
                        continue        # prevented since it was accepted: the movement checkpoint skips it, the round goes on
                    self.preflight_move(move,self._declared[move.actor_id],grants)
                self._movement_plan=(moves,grants)
                if self._reviewed_movement is not None:
                    reviewed=self._reviewed_movement
                    self._append(Phase.PRE_INITIATIVE,"MOVEMENT_AUTHORITY_PINNED",None,None,
                        {"player_visible":False,"profile_ref":reviewed.profile_ref,
                         "scene_review_ref":reviewed.scene_review_ref,
                         "party_review_ref":reviewed.party_review_ref,
                         "decision_pins":[list(d.key) for d in reviewed.profile.decisions],
                         "graph_snapshot_version":self.spatial_provider.snapshot().graph_snapshot_version,
                         "grants":[asdict(g) for g in grants],
                         "occupied_inputs":[{"actor_id":row.footprint.actor_id,
                             "source_ref":row.footprint.source_ref,
                             "approval_ref":row.occupancy_approval_ref,
                             "d1_ft":row.footprint.d1_ft,"d2_ft":row.footprint.d2_ft,
                             "height_ft":row.footprint.height_ft,
                             "orientation_degrees":row.footprint.orientation_degrees,
                             "short_exception":row.footprint.short_exception,
                             "mock_encumbrance_cn":row.mock_encumbrance_cn,
                             "mock_encumbrance_ref":row.mock_encumbrance_ref,
                             "monster_round_feet":row.monster_round_feet,
                             "character_level_record_date":row.character_level_record_date}
                             for row in reviewed.actors]})
            except (SpatialError,UnsupportedRule,CombatError,TypeError,ValueError):
                self._blocked_reason="Movement requires a verified ruling"
                self._round_started=True
                return
        self._append(Phase.PRE_INITIATIVE, "ROUND_STARTED", None, None,
                     {"surprise_opening": self._opening,
                      "declarations": "VERIFIED" if self._round_intentions else "NONE_IN_STATIONARY_FIXTURE"},
                     f"Round {self._round} begins")
        if self._opening:
            order = [self.surprise.surprising_side_id]
            self._append(Phase.PRE_INITIATIVE, "SURPRISE_OPENING_ROUND_STARTED", order[0], None,
                         {"ordinary_initiative_consumed": False})
        else:
            sides = self.definition.sides
            # Two-sided mixed dice operation is atomic for fixed preflight.
            try:
                drawn = self.roller.roll_many([self.dice.initiative[s.side_id] for s in sides],
                                              roll_group_id=f"{self.session_id}.r{self._round}.initiative")
            except (FixedRollsExhausted, FixedRollOutOfRange, InvalidRollSource):
                self._blocked_reason = "Side-initiative dice are unavailable or invalid"
                self._append(Phase.INITIATIVE, "INITIATIVE_SOURCE_UNAVAILABLE", None, None,
                             {"status": "BLOCKED", "reason": self._blocked_reason})
                self._round_started = True
                return
            raw = tuple(replace(r, roll_id=f"{self.session_id}:r{self._round}:init:{side.side_id}")
                        for side, r in zip(sides, drawn))
            values = {s.side_id: r.face for s, r in zip(sides, raw)}
            self._append(Phase.INITIATIVE, "SIDE_INITIATIVE", None, None,
                         {"rolls": [self._raw(r) for r in raw], "faces_by_side": values,
                          "rule_id": "CMB-INIT-MENTZER-1983"},
                         f"Round {self._round}: side initiative rolled")
            if raw[0].face == raw[1].face:
                # Intents/rolls are acquired in stable side order for a reproducible
                # UI cursor, but NO damage or incapacitation takes effect until
                # BOTH sides have completed the simultaneous exchange.
                self._simultaneous = True
                order = [s.side_id for s in sides]
                self._append(Phase.INITIATIVE, "SIMULTANEOUS_EXCHANGE_STARTED", None, None,
                             {"simultaneous": True, "sides": order,
                              "rule_id": "CMB-INIT-MENTZER-1983", "no_side_wins": True})
            else:
                order = [sides[0].side_id, sides[1].side_id] if raw[0].face > raw[1].face else [sides[1].side_id, sides[0].side_id]
        self._side_order = order
        self._side_index = 0
        if self._round_movement is not None:
            self._reserved_defenders={m.actor_id:() for m in self._movement_plan[0]
                if m.maneuver=="DEFEND_POSITION" and not self.legal_intent_targets(self._declared[m.actor_id])}
            if not self._opening and not self._simultaneous:
                # Ordinary unequal initiative: finish the winning side's
                # phases and commit its results before the losing side moves.
                # Delayed attacks are explicit HR-003 exceptions.
                self._setup_side_phase_steps(order)
                self._round_started = True
                return
            try:
                for side in order:
                    self._phase(side,Phase.MORALE)
                    self._phase(side,Phase.MOVEMENT)
                self._execute_fixture_movement(order, tied=self._simultaneous)
            except (SpatialError, UnsupportedRule, CombatError, TypeError, ValueError):
                self._blocked_reason = "Movement requires a verified ruling"
                self._round_started = True
                return
        if self._round_intentions is not None:
            # The opening surprise exchange is outside ordinary initiative.
            # Otherwise each lane commits independently, including ties.
            if self._opening:
                self._lanes = []
                for phase in ("MISSILE", "MAGIC", "MELEE"):
                    actors = tuple(i.actor_id for i in self._declared.values()
                                   if i.side_id == order[0] and acts_in(i, phase))
                    if actors:
                        self._lanes.append(InitiativeLane(phase, False, actors, False))
            else:
                self._lanes = [lane for phase in ("MISSILE", "MAGIC", "MELEE")
                               for lane in schedule_attack_phase(tuple(self._declared.values()), values, phase)]
                self._simultaneous = False
            if self._reserved_defenders:
                # Ordinary and delayed lanes retain their usual order/ties.
                # Only the reserved response yields to approaching attacks.
                self._lanes=[replace(l,actor_ids=tuple(a for a in l.actor_ids
                            if a not in self._reserved_defenders)) if l.phase=="MELEE" else l for l in self._lanes]
                self._lanes=[l for l in self._lanes if l.actor_ids]
                for a in self._reserved_defenders:
                    self._lanes.append(InitiativeLane("MELEE",self._declared[a].delayed,(a,),False))
            self._lane_cursor = 0
        self._round_started = True

    @traced("order")
    def _setup_side_phase_steps(self, order):
        """Build a deterministic phase cursor; no movement or dice here.

        HR-003 normal-before-delayed ordering is retained within attack
        phases. A winning delayed melee waits for ordinary losing melee.
        A winning delayed missile waits for ordinary losing missiles, if
        any. If this would also postpone a winning ordinary melee past its
        own missile phase, the pinned rules conflict: require a ruling,
        rather than silently changing HR-003 or side initiative. A winning
        spell is in the same position as that melee (DES-001.4.2, R2).
        """
        winner,loser=order
        def actors(side,phase,delayed):
            return tuple(i.actor_id for i in self._declared.values()
                if i.side_id==side and i.delayed==delayed and acts_in(i,phase)
                and i.actor_id not in self._reserved_defenders)
        def checkpoint(side,phase):
            self._side_phase_steps.append((side,phase,None))
        def lane(side,phase,delayed,ids):
            if ids:
                self._side_phase_steps.append((side,Phase(phase),InitiativeLane(phase,delayed,ids,False)))
        deferred_missiles=actors(winner,"MISSILE",True)
        losing_normal_missiles=actors(loser,"MISSILE",False)
        if (deferred_missiles and losing_normal_missiles and (actors(winner,"MAGIC",False) or any(
                self._declared[a].action=="ATTACK_MELEE" for a in actors(winner,"MELEE",False)))):
            self._blocked_reason="Delayed missile and side-phase ordering require an explicit ruling"
            self._append(Phase.INITIATIVE,"PHASE_ORDER_RULING_REQUIRED",None,None,
                         {"player_visible":False,"rule_id":DELAY_RULE})
            return
        for side in order:
            for phase in (Phase.MORALE,Phase.MOVEMENT,Phase.MISSILE):
                checkpoint(side,phase)
            lane(side,"MISSILE",False,actors(side,"MISSILE",False))
            if side==loser and losing_normal_missiles:
                lane(winner,"MISSILE",True,deferred_missiles)
            if side!=winner or not losing_normal_missiles:
                lane(side,"MISSILE",True,actors(side,"MISSILE",True))
            checkpoint(side,Phase.MAGIC)
            lane(side,"MAGIC",False,actors(side,"MAGIC",False))
            checkpoint(side,Phase.MELEE)
            lane(side,"MELEE",False,actors(side,"MELEE",False))
        for side in order:
            lane(side,"MELEE",True,actors(side,"MELEE",True))
        for a in self._reserved_defenders:
            lane(self._round_side(a),"MELEE",self._declared[a].delayed,(a,))

    def _round_side(self, actor_id: str) -> str:
        """Whose initiative it acts on this round: fixed by its declaration, whatever happens to an influence meanwhile."""
        declared = self._declared.get(actor_id)
        return self._actors[actor_id].side_id if declared is None else declared.side_id

    @traced("order","tied")
    def _execute_fixture_movement(self, order, *, tied):
        """Consume trusted per-round declarations through the shared graph.

        Only explicitly enabled synthetic fixtures can reach this path.
        Existing attack scheduler runs after the movement checkpoint.
        """
        from aidm.movement import MoveIntent, MovementAllowance
        intents, grants = self._movement_plan
        if (not isinstance(intents, tuple) or not isinstance(grants, tuple)
                or any(not isinstance(i, MoveIntent) for i in intents)
                or any(not isinstance(g, MovementAllowance) for g in grants)
                or len({i.actor_id for i in intents}) != len(intents)):
            raise CombatError("Invalid movement declarations")
        eligible=[]
        for i in intents:
            if i.actor_id not in self._actors:
                raise CombatError("Unknown movement actor")
            if self._round_side(i.actor_id) not in order:
                continue
            if (self._round,i.actor_id) in self._movement_done:
                raise CombatError("Movement already consumed")
            if not self.can_declare(i.actor_id) or self.effect_denial(i.actor_id,"MOVE") is not None:
                # Pre-initiative plans are frozen, not guaranteed execution.
                # Earlier committed casualties, conditions and morale can
                # revoke eligibility before this actor's movement checkpoint.
                self._append(Phase.MOVEMENT,"MOVEMENT_INCAPACITATED_SKIP",
                    self._actors[i.actor_id].side_id,i.actor_id,
                    {"player_visible":False,"dice_consumed":False})
                continue
            if i.maneuver == "RETREAT" and self._declared[i.actor_id].action != "HOLD":
                raise CombatError("Retreat cannot attack")
            eligible.append(i)
        moving=tuple(i for i in eligible if i.maneuver!="DEFEND_POSITION")
        if tied:
            batches=(moving,)
        else:
            batches=[]
            for side in order:
                side_moves=tuple(i for i in moving if self._round_side(i.actor_id)==side)
                if any(i.coordinated for i in side_moves):
                    batches.append(side_moves)
                else:
                    batches.extend((i,) for i in side_moves)
        moved=self._round_moved_actor_ids
        for batch in batches:
            if not batch:
                continue
            version=self.spatial_provider.snapshot().graph_snapshot_version
            # Re-evaluate semantic approaches against the currently committed
            # graph, not against future/opposing intentions. Tied batch is
            # still computed entirely from the same starting snapshot.
            resolved=[]
            for move in batch:
                actor_id=move.actor_id
                if move.contact_arc_degrees is not None:
                    # Recheck the anchor against the current checkpoint.
                    try:
                        self.preflight_move(move,self._declared[actor_id],grants)
                    except ValueError:
                        node=next(n for n in self.spatial_provider.snapshot().nodes if n.entity_id==actor_id)
                        move=replace(move,destination=(node.x_ft,node.y_ft,node.z_ft),contact_arc_degrees=None)
                    resolved.append(move)
                    continue
                if move.maneuver=="NORMAL" and self._engaged(actor_id):
                    # Contact established earlier in this phase prevents an
                    # undeclared disengagement. No second move or extra attack.
                    node=next(n for n in self.spatial_provider.snapshot().nodes if n.entity_id==actor_id)
                    resolved.append(replace(move,destination=(node.x_ft,node.y_ft,node.z_ft),waypoints=()))
                    continue
                if move.coordinated or move.approach_target is None:
                    resolved.append(move)
                    continue
                intent=self._declared[actor_id]
                target=move.approach_target
                legal=self.legal_intent_targets(intent)
                if self._strict_melee_target(actor_id,()) is None and legal:
                    target=self.nearest_target(actor_id,legal)
                prospective=self.legal_intent_targets(intent,prospective=True)
                if self._strict_melee_target(actor_id,()) is None and not legal:
                    target=self.nearest_target(actor_id,prospective,require_los=False)
                waypoints=()
                if target not in prospective:
                    node=next(n for n in self.spatial_provider.snapshot().nodes if n.entity_id==actor_id)
                    destination=(node.x_ft,node.y_ft,node.z_ft)
                else:
                    preview=self.spatial_provider.best_approach(actor_id,target,grants,
                        expected_version=version,round_index=self._round)
                    destination=preview.destination
                    waypoints=preview.waypoints
                resolved.append(replace(move,destination=destination,approach_target=target,
                                        waypoints=waypoints))
            # In a tie, an opposing movement can invalidate a fixed anchor.
            # Preserve the declared attack and consumed phase, cancel only the
            # unsupported arc before the joint sweep.
            nodes={n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in self.spatial_provider.snapshot().nodes}
            moving_ids={m.actor_id for m in resolved if m.contact_arc_degrees is not None
                        or m.waypoints or m.destination!=nodes[m.actor_id]}
            resolved=[replace(m,destination=nodes[m.actor_id],contact_arc_degrees=None)
                      if m.contact_arc_degrees is not None and m.approach_target in moving_ids
                      else m for m in resolved]
            receipts=self.spatial_provider.move_batch(tuple(resolved),grants,expected_version=version,
                                                      round_index=self._round)
            before=self._version
            self._version+=1
            self._movement_done.update((self._round,i.actor_id) for i in batch)
            self._append(Phase.MOVEMENT,"MOVEMENT_COMMITTED",None,None,
                         {"receipts":[asdict(r) for r in receipts],
                          "graph_snapshot_version":self.spatial_provider.snapshot().graph_snapshot_version,
                          "player_visible":False},before=before)
            self._effects_react([("MOVES",r.actor_id,None,None) for r in receipts if r.actual_feet>0],
                                f"{self.definition.encounter_id}:event:{self._events[-1].seq}")
            for receipt in receipts:
                if receipt.actual_feet>0:
                    moved.add(receipt.actor_id)
                actor=self._actors[receipt.actor_id]
                if self._player_visible(actor):
                    self._append(Phase.MOVEMENT,"MOVEMENT_RESOLVED",actor.side_id,receipt.actor_id,
                        {"actual_feet":receipt.actual_feet,"maneuver":receipt.maneuver,
                         "origin":receipt.origin,"destination":receipt.destination,
                         "stopped_at_contact":receipt.stopped_at_contact},
                        f"{actor.display_name} moves {receipt.actual_feet:.6g} ft: "
                        + "("+", ".join(f"{v:.6g}" for v in receipt.origin)+") -> "
                        + "("+", ".join(f"{v:.6g}" for v in receipt.destination)+")"
                        + (f" ({receipt.maneuver.replace('_',' ').lower()})" if receipt.maneuver!="NORMAL" else ""))
        for a in self._reserved_defenders:
            self._reserved_defenders[a]=tuple(t for t in self.legal_intent_targets(self._declared[a]) if t in moved)

    def _begin_side_turn(self) -> bool:
        if self._movement_enabled and not self._opening and len(self._side_order)==2 and self._side_phase_steps:
            # One checkpoint at a time. The previous attack lane must have
            # exhausted its queue before another side's movement can run.
            while self._lane_cursor < len(self._side_phase_steps):
                side,phase,lane=self._side_phase_steps[self._lane_cursor]
                self._lane_cursor+=1
                if lane is not None:
                    return self._start_attack_lane(lane)
                self._active_phase=phase
                self._phase(side,phase)
                if self._blocked_reason:
                    return False
                if phase is Phase.MOVEMENT:
                    try:
                        self._refresh_dead_occupancy()
                        self._execute_fixture_movement((side,),tied=False)
                    except (SpatialError,UnsupportedRule,CombatError,TypeError,ValueError):
                        self._blocked_reason="Movement requires a verified ruling"
                        return False
            return False
        if self._round_intentions is not None:
            # Finish the preceding lane before allowing any actor in the next
            # lane to act. Tied ordinary attacks cannot be deferred until slow
            # attacks; casualties from the first lane must already be visible.
            if self._simultaneous:
                self._resolve_simultaneous()
                if self._blocked_reason:
                    return False
                self._check_outcome()
                if self._outcome:
                    return False
            if self._lane_cursor >= len(self._lanes):
                return False
            lane = self._lanes[self._lane_cursor]
            if self._missile_scene is not None:
                # Shared phase-local scheduler: finish missile lanes before
                # entering magic and melee lanes.
                phases = ()
                if self._lane_cursor == 0:
                    phases = ((Phase.MISSILE,) if self._movement_enabled else
                              (Phase.MORALE, Phase.MOVEMENT, Phase.MISSILE))
                begun = self._lane_cursor > 0
                if lane.phase != "MISSILE" and not (begun and self._active_phase in (Phase.MAGIC, Phase.MELEE)):
                    phases += (Phase.MAGIC,)
                if lane.phase == "MELEE" and not (begun and self._active_phase is Phase.MELEE):
                    phases += (Phase.MELEE,)
                for phase in phases:
                    for side_id in self._side_order:
                        self._phase(side_id, phase)
                        if self._blocked_reason:
                            return False
            elif self._lane_cursor == 0:
                for side_id in self._side_order:
                    phases=((Phase.MISSILE,Phase.MAGIC,Phase.MELEE) if self._movement_enabled else
                            (Phase.MORALE,Phase.MOVEMENT,Phase.MISSILE,Phase.MAGIC,Phase.MELEE))
                    for phase in phases:
                        self._phase(side_id, phase)
                        if self._blocked_reason:
                            return False
            self._lane_cursor += 1
            return self._start_attack_lane(lane)
        if self._side_index >= len(self._side_order):
            return False
        side_id = self._side_order[self._side_index]
        self._side_index += 1
        for phase in (Phase.MORALE, Phase.MOVEMENT, Phase.MISSILE, Phase.MAGIC, Phase.MELEE):
            self._phase(side_id, phase)
            if self._blocked_reason:
                return False
        side = next(s for s in self.definition.sides if s.side_id == side_id)
        self._queue = [a.encounter_actor_id for a in side.members]
        self._queue_index = 0
        return True

    @traced("lane")
    def _start_attack_lane(self, lane):
        self._active_phase = Phase(lane.phase)
        self._queue = list(lane.actor_ids)
        self._queue_index = 0
        self._simultaneous = lane.simultaneous
        self._append(self._active_phase, "INITIATIVE_LANE_STARTED", None, None,
                     {"phase": lane.phase, "delayed": lane.delayed,
                      "simultaneous": lane.simultaneous, "actor_ids": list(lane.actor_ids),
                      "rule_id": DELAY_RULE,
                      "base_shield_rule_id": "BASIC83-TWO-HANDED-NO-SHIELD",
                      "delay_sources": {a: list(self._declared[a].delay_sources)
                                        for a in lane.actor_ids}})
        return True

    @staticmethod
    def _raw(roll: RawDieResult) -> dict[str, Any]:
        return {"roll_id": roll.roll_id, "die_id": roll.die_id, "sides": roll.sides,
                "face": roll.face, "source": roll.source.value,
                "queue_position": roll.queue_position, "correlation_id": roll.correlation_id}

    def _attack_display_context(self, actor: Combatant, target: Combatant,
                                hit: bool, damage: int, *, weapon_ref: str,
                                missile: bool = False) -> dict | None:
        """Freeze actual executed weapon and observable identity at resolution.

        Use the selected, rule-validated reference, never a later loadout or
        an inferred natural attack. Labels come from the authored equipment
        snapshot; the existing reference provider validates the exact ID.
        Original public_message remains the existing model input.
        """
        if not all(self._player_visible(a) for a in (actor, target)):
            return None
        forms = pronouns(actor.sex) if actor.side_id == self._party and actor.sex_source_ref else None
        subject, possessive = forms if forms is not None else (None, None)
        labels = [item.label for item in actor.equipped_items if item.item_ref == weapon_ref]
        label = labels[0] if len(labels) == 1 else None
        text = f"{actor.display_name} {'hits' if hit else 'misses'} {target.display_name}"
        # Keep existing hit/miss vocabulary; place the weapon after the
        # damage result in melee, and before it for existing missile text.
        instrument = (f" with {possessive} {label}" if possessive and label
                      else f" using {label}" if label else "")
        if missile:
            text += instrument
        if hit:
            text += f" for {damage} damage"
        if not missile:
            text += instrument
        if not label and subject:
            text = f"{actor.display_name} attacks {target.display_name}; {subject} {'hits' if hit else 'misses'}"
            if hit:
                text += f" for {damage} damage"
        return {"subject_pronoun": subject, "possessive_pronoun": possessive,
                "actor_label": actor.display_name, "target_label": target.display_name,
                "source_ref": actor.sex_source_ref if forms else None,
                "weapon_ref": weapon_ref, "weapon_label": label, "text": text}

    def _is_with_the_party(self, actor_id: str) -> bool:
        """An opponent under a party member's influence that is fighting nobody of the party."""
        return self.acts_for(actor_id) == self._party and all(
            self.at_peace(actor_id, m.encounter_actor_id) or self._is_dead(m.encounter_actor_id)
            for m in self.definition.party.members)

    def _check_outcome(self) -> None:
        if self._outcome:               # a battle is closed once; a tied exchange may already have done it
            return
        self._release_fallen_lights()
        fled = self._morale.escaped_actor_ids if self._morale else frozenset()
        party_alive = any(self._hp[a.encounter_actor_id] > 0
                          and a.encounter_actor_id not in fled
                          for a in self.definition.party.members)
        # Unavailable members of a broken morale group did not escape.
        # Preserve the existing mocked encounter-end rule for that group,
        # without falsely tagging those members as withdrawn.
        neutralised = self._morale.unavailable_members_of_broken_groups() if self._morale else frozenset()
        foes_alive = any(self._hp[a.encounter_actor_id] > 0 and a.encounter_actor_id not in fled
                         and a.encounter_actor_id not in neutralised and not self._is_with_the_party(a.encounter_actor_id)
                         for s in self.definition.sides[1:] for a in s.members)
        if not foes_alive or not party_alive:
            self._outcome = "PARTY_VICTORY" if party_alive else "PARTY_DEFEAT" if foes_alive else "UNRESOLVED_MUTUAL_DEFEAT"
            if self.clock_runtime is not None and self._round_started:
                # HR-004: count the genuinely started terminal round for time
                # only. Do not invent completed phases or outstanding actions.
                self._append(Phase.DM_END, "TERMINAL_ROUND_ACCOUNTED", None, None,
                             {"house_rule_ref": "HR-004-v1.0",
                              "outcome": self._outcome, "time_only": True,
                              "player_visible": False})
                self._after_clock_event(self._events[-1])
                if self._blocked_reason:
                    return
            self._append(Phase.DM_END, "ENCOUNTER_TERMINAL", None, None,
                         {"outcome": self._outcome, "rule_id": (
                             "MORALE_MOCKED_ESCAPE_ALL_OPPONENTS"
                             if not foes_alive and any(
                                 a.encounter_actor_id in fled
                                 for force in self.definition.opposing_forces
                                 for a in force.side.members)
                             else "FIXTURE_END_ALL_INCAPACITATED")},
                         f"Combat ends: {self._outcome}")
            self._after_clock_event(self._events[-1])
            if not self._blocked_reason:
                self._close_lighting()
                self._close_casting()

    def _release_fallen_lights(self) -> None:
        """A combatant that has fallen cannot keep hold of a light: it goes to the ground where it fell, still burning.

        DES-018.2.3 (BON, 23 Dec): the Bookkeeper must not go on naming a fallen combatant as the carrier. Fallen is the
        engine's own death rule (0 hit points or a verified DEAD condition); a combatant that is merely asleep or under
        control is alive and keeps its grip (HOUSE_ASSUMPTION, owner to confirm). The Bookkeeper keeps the source and its
        burn deadline and only changes where it is; no action is spent. Idempotent, and private: the player sees the
        light where it lies through the GeoGraph, not through a log line that could name an unseen carrier. This runs
        at every point where hit points can have changed (every outcome check), so no commit path can miss it.
        """
        bookkeeper, runtime = self._bookkeeper, self._lighting
        if bookkeeper is None or runtime is None or bookkeeper.encounter_id != self.definition.encounter_id:
            return
        ledger = runtime.ledger
        fallen = [m for m in self.definition.members
                  if self._is_dead(m.encounter_actor_id) and ledger.held_by(m.encounter_actor_id)]
        if not fallen:
            return
        released = []
        try:
            self._sync_lighting()
            if self._blocked_reason:
                return
            positions = self._light_positions()
            for actor in fallen:
                down = bookkeeper.release_fallen(
                    self.definition.encounter_id, actor.encounter_actor_id, round_index=self._round,
                    positions=positions, witness_sides=self._light_facts(actor).witness_sides)
                if down:
                    released.append((actor, down))
        except Exception:
            self._blocked_reason = "Illumination could not put down a fallen combatant's light"
            self._append(Phase.DM_END, "ILLUMINATION_RELEASE_FAILED", None, None, {"player_visible": False})
            return
        for actor, down in released:
            before = self._version
            self._version += 1
            self._append(Phase.DM_END, "LIGHT_DROPPED_BY_FALLEN", actor.side_id, actor.encounter_actor_id,
                         {"lights": [{"source_id": f.source_id, "position_ft": list(f.position), "state": f.state,
                                      "remaining_seconds": f.remaining_seconds} for f in down],
                          "player_visible": False}, None, before=before)

    def _close_lighting(self) -> None:
        """The fight is over: hand the lights and last positions back to the expedition (state is kept, not reset)."""
        bookkeeper = self._bookkeeper
        if bookkeeper is None or bookkeeper.encounter_id != self.definition.encounter_id:
            return
        try:
            self._sync_lighting()
            closed = bookkeeper.end_combat(
                self.definition.encounter_id,
                opposition=tuple(a.encounter_actor_id for a in self.definition.members if a.side_id != self._party),
                fallen=tuple(ident for ident, hp in self._hp.items() if hp <= 0),
                positions=self._light_positions(),
                equipment_hands={m.encounter_actor_id: self._equipment_hands(m) for m in self.definition.members})
        except Exception:
            self._blocked_reason = "Illumination could not close the combat"
            self._append(Phase.DM_END, "ILLUMINATION_CLOSE_FAILED", None, None, {"player_visible": False})
            return
        if closed.dropped_sources:
            before = self._version
            self._version += 1
            self._append(Phase.DM_END, "LIGHTS_LEFT_WHERE_THEY_FELL", None, None,
                         {"source_ids": list(closed.dropped_sources), "mode": closed.mode, "player_visible": False},
                         None, before=before)

    def _condition_failure(self, event: CombatEvent) -> None:
        self._blocked_reason = "Verified condition/clock integration needs investigation"
        self._append(Phase.DM_END, "CONDITION_INTEGRATION_BLOCKED", None, None,
                     {"source_event_seq": event.seq, "player_visible": False})

    def _after_committed_melee(self, event: CombatEvent) -> None:
        if self.condition_runtime is None:
            return
        try:
            result = self.condition_runtime.after_committed_hit(event)
            if result is not None:
                self._refresh_dead_occupancy()
                self._append(Phase.MELEE, "CONDITION_TRANSITION_COMMITTED", None,
                             result.receipt.actor_id,
                             {"receipt": asdict(result.receipt),
                              "source_event_id": result.source_event_id,
                              "correlation_id": result.correlation_id,
                              "private_original_player_text": result.private_original_player_text,
                              "private_source_rule_ref": result.private_source_rule_ref},
                             result.player_safe_message)
        except Exception:
            # The attack is already committed. Never claim rollback or continue
            # past an uncertain condition result; inspect the private ledger.
            self._condition_failure(event)

    def _after_clock_event(self, event: CombatEvent) -> None:
        if self.clock_runtime is None:
            return
        try:
            receipt, expiry = self.clock_runtime.after_clock_event(event)
            if receipt is not None:
                self._append(Phase.DM_END, "GAMECLOCK_ADVANCED", None, None,
                             {"receipt": asdict(receipt), "player_visible": False})
            if expiry is not None:
                for entry in expiry.receipts:
                    self._append(Phase.DM_END, "CONDITION_EXPIRY_COMMITTED", None,
                                 entry.actor_id, {"receipt": asdict(entry), "player_visible": False})
                if self.effects is not None:
                    # DES-001.4.2: told like every other change of an effect, and only while the combatant is in view.
                    self._journal_effects(self.effects.expired(expiry.receipts))
                else:
                    for message in expiry.player_safe_messages:
                        self._append(Phase.DM_END, "CONDITION_EXPIRED_PUBLIC", None, None, {}, message)
        except Exception:
            self._condition_failure(event)
        if not self._blocked_reason:
            self._settle_effects()              # lights of effects that just expired go out before the ledger is synced
            self._settle_later_saves()
        if self._lighting is not None and not self._blocked_reason:
            self._sync_lighting()
        if self.effects is not None and event.kind == "ENCOUNTER_TERMINAL":
            left = self.effects.open_effects()
            if left:
                self._append(Phase.DM_END, "EFFECTS_STILL_ACTIVE", None, None,
                             {"effects": list(left), "player_visible": False})

    def _next_round(self) -> None:
        self._append(Phase.DM_END, "ROUND_COMPLETED", None, None,
                     {"status": "NO_UNVERIFIED_SPECIAL_OUTCOME"}, f"Round {self._round} ends")
        self._after_clock_event(self._events[-1])
        if self._blocked_reason:
            return
        if self._opening:
            self._append(Phase.PRE_INITIATIVE, "SURPRISE_OPENING_ROUND_COMPLETED",
                         self.surprise.surprising_side_id, None, {"consumed_once": True})
        self._opening = False
        self._round += 1
        self._round_started = False
        self._queue = []
        self._queue_index = 0
        self._side_order = []
        self._side_index = 0
        self._simultaneous = False
        self._simultaneous_effects = []
        self._previous_declared = self._declared
        self._declared = {}
        self._accepted_intentions = None
        self._accepted_targets = {}
        self._accepted_spells = {}
        self._target_only = frozenset()
        self._replacement = None
        self._replacement_choices = {}
        self._accepted_tactics = {}
        self._accepted_moves = ()
        self._accepted_grants = ()
        self._grant_snapshot = None
        self._reserved_defenders = {}
        self._round_moved_actor_ids.clear()
        self._side_phase_steps=[]
        self._movement_done.clear()
        self._accepted_text = None
        self._accepted_correlation = None
        self._lanes = []
        self._lane_cursor = 0
        self._active_phase = Phase.MELEE

    def _resolve_simultaneous(self) -> None:
        """Apply all valid tied-side actions against a single pre-effect HP state.

        Stable decision acquisition order is NOT a combat initiative order.
        A combatant alive when the exchange began gets its eligible attack even
        if the other side's staged attack would incapacitate it. All HP deltas
        commit together after both sides have supplied their commands.
        """
        if not self._simultaneous:
            return
        if self._active_phase is Phase.MAGIC:
            return self._resolve_simultaneous_magic()
        effects = self._simultaneous_effects
        start_hp = dict(self._hp)
        totals: dict[str, int] = {}
        for effect in effects:
            if effect["kind"] in ("ATTACK_MELEE", "ATTACK_MISSILE"):
                target = effect["target_id"]
                totals[target] = totals.get(target, 0) + effect["damage"]
        after_hp = dict(start_hp)
        for target, damage in totals.items():
            after_hp[target] = max(0, start_hp[target] - damage)
        after_hp.update({e["target_id"]: 0 for e in effects if e.get("killing_blow")})
        before_version = self._version
        self._version += 1
        self._hp = after_hp
        self._refresh_dead_occupancy()
        committed_attacks = []
        attacks = []
        for effect in effects:
            actor_id = effect["actor_id"]
            actor = self._actors[actor_id]
            if effect["kind"] in ("ATTACK_MELEE", "ATTACK_MISSILE"):
                target = effect["target_id"]
                details = dict(effect["details"])
                details.update(hp_before=start_hp[target], hp_after=after_hp[target],
                               simultaneous=True, aggregate_damage=totals[target],
                               resolution="ONE_SIMULTANEOUS_HP_COMMIT")
                phase = Phase.MISSILE if effect["kind"] == "ATTACK_MISSILE" else Phase.MELEE
                self._append(phase, phase.value + "_RESOLVED", actor.side_id, actor_id,
                             details, effect["public_message"], before=before_version)
                resolved = self._events[-1]
                attacks.append(resolved)
                if effect.get("unseen_notice") is not None:
                    # A tied exchange reports a fall once, at the commit; each landed unseen blow is reported once here.
                    self._append_unseen_damage(resolved, self._actors[target], effect["unseen_notice"], effect["damage"],
                                               delivery="MISSILE" if phase is Phase.MISSILE else "MELEE",
                                               simultaneous=True, fell=False, before=before_version)
                if phase is Phase.MELEE:
                    committed_attacks.append(resolved)
            else:
                self._append(Phase.MELEE, "ACTION_HELD", actor.side_id, actor_id,
                             {"command_id": effect["command_id"], "status": "NO_ATTACK",
                              "simultaneous": True, **({"reason":effect.get("hold_reason","DECLARED_HOLD")} if self._movement_enabled else {}),
                              **{k: v for k, v in effect.items() if k == "private_held_off"}}, effect["public_message"],
                             before=before_version)
        self._append(self._active_phase, "SIMULTANEOUS_EXCHANGE_COMMITTED", None, None,
                     {"simultaneous": True, "action_count": len(effects),
                      "state_version_before": before_version,
                      "state_version_after": self._version,
                      "hp_deltas": {target: after_hp[target] - start_hp[target]
                                    for target in sorted(totals)},
                      "all_eligible_actions_resolved": True},
                     f"Round {self._round} simultaneous exchange resolves",
                     before=before_version)
        self._simultaneous = False
        self._simultaneous_effects = []
        for event in committed_attacks:
            self._after_committed_melee(event)
            if self._blocked_reason:
                return
        for event in attacks:           # every roll of the exchange is already committed; only now may effects change
            self._effects_after_attack(event)
            if self._blocked_reason:
                return
        if totals:
            self._observe_morale(f"combat{len(self._events)}")
        # The caller checks the terminal outcome exactly once after this batch.

    @traced()
    def next_decision(self) -> Decision | None:
        """Stop at exact actor turn; caller supplies human or agent intent.

        This method never selects an action, rolls attack/damage, or changes HP.
        """
        with self._lock:
            if self._outcome or self._blocked_reason:
                return None
            if self._pending:
                return self._pending
            if self._replacement is not None:
                # DES-004.3.11: waiting for the player's replacement choice.
                return None
            self._refresh_dead_occupancy()
            self._check_outcome()
            if self._outcome or not self._refresh_effects():
                return None
            while True:
                if not self._round_started:
                    if self.awaiting_round_declaration():
                        return None
                    self._setup_round()
                    if self._blocked_reason:
                        return None
                if self._queue_index >= len(self._queue):
                    if not self._begin_side_turn():
                        if self._blocked_reason:
                            return None
                        if self._simultaneous:
                            self._resolve_simultaneous()
                            if self._blocked_reason:
                                return None
                        self._check_outcome()
                        if self._outcome:
                            return None
                        self._next_round()
                        if self._blocked_reason:
                            return None
                        continue
                while self._queue_index < len(self._queue):
                    actor_id = self._queue[self._queue_index]
                    self._queue_index += 1
                    fled = self._morale.escaped_actor_ids if self._morale else frozenset()
                    magic = self._active_phase is Phase.MAGIC
                    if magic and self._spoil_interrupted_casting(actor_id):
                        continue
                    verified_incap, denied = (), None
                    if self._condition_state is not None:
                        verified_incap = self._condition_state.named(actor_id,"ASLEEP","CONTROLLED","DEAD")
                        denied = self.effect_denial(actor_id,"HOLD")
                        if denied is not None:
                            verified_incap = (*verified_incap,denied.label)
                    if self._hp[actor_id] <= 0 or actor_id in fled or verified_incap:
                        reason = ("MORALE_ESCAPED" if actor_id in fled else
                                  "HP_ZERO" if self._hp[actor_id] <= 0 else
                                  "VERIFIED_CONDITION_UNABLE_TO_ACT")
                        self._append(self._active_phase, "INCAPACITATED_SKIP",
                                     self._actors[actor_id].side_id, actor_id,
                                     {"reason": reason,
                                      "verified_conditions": list(verified_incap)},
                                     (f"{self._actors[actor_id].display_name} cannot act{self._own_state(denied)}" if self._movement_enabled
                                      and self._player_visible(self._actors[actor_id]) else None))
                        continue
                    actor = self._actors[actor_id]
                    kind = self._declared[actor_id].action if actor_id in self._declared else "ATTACK_MELEE"
                    if magic and not self._magic_ready(actor_id):
                        if self._blocked_reason:
                            return None
                        continue
                    denied = None if kind in NO_WEAPON else self.effect_denial(actor_id, kind)
                    if denied is not None:
                        # The order was legal when given; an effect that came since prevents it. Nothing is rolled.
                        visible = self._player_visible(actor)
                        self._append(self._active_phase, "ACTION_PREVENTED_BY_EFFECT", actor.side_id, actor_id,
                                     {"action": kind, "effect_id": denied.effect_id, "label": denied.label,
                                      "private_passage": denied.passage, "dice_consumed": False, "ammo_spent": False,
                                      "player_visible": visible},
                                     f"{actor.display_name} can no longer attack{self._own_state(denied)}" if visible else None)
                        continue
                    if self._active_phase is Phase.MISSILE and self._declared[actor_id].action == "ATTACK_MISSILE":
                        # DES-001.3.2 (COMBAT-013): movement, a kill or a withdrawal since the declaration decides here.
                        engaging = self._engaging_opponents(actor_id)
                        if engaging:
                            self._lose_shot_to_melee(actor, engaging)
                            continue
                    eligible = () if magic else tuple(target.encounter_actor_id for target in self.definition.members
                                     if self._may_strike_now(actor_id, target.encounter_actor_id)
                                     and not self._is_dead(target.encounter_actor_id)
                                     and target.encounter_actor_id not in fled
                                     and (actor.controller is not Controller.HUMAN or self._player_visible(target))
                                     and (self._missile_eligible(actor_id, target.encounter_actor_id)
                                          if self._active_phase is Phase.MISSILE else self._melee_eligible(actor_id, target.encounter_actor_id)))
                    if self._fallen_target_fallback(actor_id):
                        current=self.legal_intent_targets(self._declared[actor_id])
                        eligible=tuple(t for t in eligible if t in current)
                    if actor_id in self._reserved_defenders:
                        eligible=tuple(t for t in eligible if t in self._reserved_defenders[actor_id])
                        preferred=self._strict_melee_target(actor_id,fled)
                        if preferred is not None:
                            eligible=tuple(t for t in eligible if t==preferred)
                        if not eligible:
                            visible=self._player_visible(actor)
                            self._append(Phase.MELEE,"DEFENCE_EXPIRED",actor.side_id,actor_id,
                                         {"dice_consumed":False,"player_visible":visible},
                                         f"{actor.display_name}'s reserved defence expires without an eligible attack" if visible else None)
                            continue
                    resolved=None
                    if (self._movement_enabled and self._active_phase is Phase.MELEE
                            and self._declared[actor_id].action=="ATTACK_MELEE"
                            and actor_id not in self._reserved_defenders):
                        named=self._accepted_targets.get(actor_id)
                        if named in self._actors:
                            # DES-004.3.11: at the attack checkpoint a named
                            # target is a preference, binding only when the
                            # order is target-only. Current geometry decides.
                            verdict,eligible,resolved=self._reassess_named_attack(actor_id,named,eligible,fled)
                            if verdict=="PAUSE":
                                return None
                            if verdict=="SKIP":
                                continue
                        elif not eligible:
                            verdict,_,_=self._lose_attack(actor_id,None,True,None,"NO_ELIGIBLE_CONTACT")
                            if verdict=="PAUSE":
                                return None
                            continue
                    if (self._movement_enabled and self._managed_rounds and self._active_phase is Phase.MISSILE
                            and self._declared[actor_id].action=="ATTACK_MISSILE"):
                        named=self._accepted_targets.get(actor_id)
                        if named in self._actors:
                            verdict,eligible,resolved=self._reassess_named_attack(actor_id,named,eligible,fled)
                            if verdict=="PAUSE":
                                return None
                            if verdict=="SKIP":
                                continue
                    if self._active_phase is Phase.MISSILE and not eligible:
                        if self._fallen_target_fallback(actor_id):
                            self._append(Phase.MISSILE,"NO_LEGAL_MISSILE_TARGET",actor.side_id,actor_id,
                                {"dice_consumed":False,"ammo_spent":False,"reason":"FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT"},
                                f"{actor.display_name} has no legal missile target (no eligible replacement)"
                                if self._player_visible(actor) else None)
                            continue
                        if self._managed_rounds:
                            self.pause_managed_round("NO_VERIFIED_MISSILE_TARGET", actor_id)
                            return None
                        self._append(Phase.MISSILE, "NO_LEGAL_MISSILE_TARGET", actor.side_id, actor_id,
                                     {"dice_consumed": False, "ammo_spent": False},
                                     f"{actor.display_name} has no legal missile target" if self._player_visible(actor) else None)
                        continue
                    status = (CombatStatus.NEEDS_PLAYER_INPUT if actor.controller is Controller.HUMAN
                              else CombatStatus.NEEDS_AGENT_INPUT)
                    if magic and self._accepted_targets.get(actor_id) is not None:
                        eligible = (self._accepted_targets[actor_id],)
                    token = f"{self.session_id}:r{self._round}:v{self._version}:s{len(self._events)}:{actor_id}"
                    self._pending = Decision(self.session_id, self.definition.encounter_id,
                                             actor_id, actor.side_id, self._round, self._version,
                                             token, eligible, status, resolved)
                    self._append(self._active_phase, "INTENT_REQUIRED", actor.side_id, actor_id,
                                 {"controller": actor.controller.value, "status": status.value,
                                  "target_ids": eligible})
                    return self._pending
                # Side just finished; next loop enters the next side (or round).

    def _morale_facts(self) -> tuple[MoraleActor, ...]:
        """Read current HP + verified condition ledger, without invented deaths."""
        facts = []
        for actor in self.definition.members:
            statuses: tuple[str, ...] = ()
            if self._condition_state is not None:
                active = tuple(c for c in self._condition_state.get_active(actor.encounter_actor_id).active
                               if c.criteria is None)
                # Other conditions are NOT synonymous with being unable to act.
                statuses = tuple(c.code for c in active
                                 if c.code in ("ASLEEP", "CONTROLLED", "DEAD"))
            if "CONTROLLED" not in statuses and (self._incapacitated_by_effect(actor.encounter_actor_id)
                                                 or self.influence_on(actor.encounter_actor_id) is not None):
                # The morale processor's generic "lost to its group at present": it cannot act, or acts for somebody else.
                statuses = (*statuses, "CONTROLLED")
            facts.append(MoraleActor(
                actor.encounter_actor_id, actor.origin.value,
                self._initial_hp[actor.encounter_actor_id],
                self._hp[actor.encounter_actor_id],
                statuses, "DEAD" in statuses,
            ))
        return tuple(facts)

    def _record_morale_events(self, events: tuple, *, initial: bool = False) -> None:
        if self._morale is None:
            return
        for event in events:
            if event.seq in self._morale_recorded_events:
                continue
            self._morale_recorded_events.add(event.seq)
            subject = next(s for s in self._morale._subjects
                           if s.subject_id == event.subject_id)
            # Preserve subject privacy; withdrawal names are actual committed
            # escape members, not the original morale-check roster.
            display_ids = (event.details["escaped_actor_ids"]
                           if event.kind in ("ESCAPED", "MORALE_NO_FIGHT") else subject.actor_ids)
            visible = all(self._player_visible(self._actors[actor_id])
                          for actor_id in subject.actor_ids)
            msg = None
            display = None
            if visible and event.kind in ("MORALE_CHECK", "MORALE_AUTO_STEADFAST",
                                           "ESCAPED", "MORALE_NO_FIGHT"):
                names = ", ".join(self._actors[a].display_name for a in display_ids)
                if event.kind == "MORALE_CHECK":
                    verdict = ("passed — stands firm" if event.details["passed"]
                               else "failed — withdraws")
                    msg = f"Morale check: {names} — {verdict}"
                    # Decision and actual conduct are separate committed
                    # events. Do not describe withdrawal at the check itself.
                    roll = format_morale_roll(event)
                    display = (f"Morale check: {names} — {roll} — "
                               f"{'passed; stands firm' if event.details['passed'] else 'failed; morale breaks'}")
                elif event.kind == "MORALE_AUTO_STEADFAST":
                    msg = f"Morale: {names} — stands firm (no roll)"
                    display = msg
                else:
                    msg = f"{names} withdraws from combat (mocked escape; no pursuit)"
                    display = (f"Morale: {names} — refuses to fight; withdraws from combat (mocked escape; no pursuit)"
                               if event.kind == "MORALE_NO_FIGHT"
                               else f"{names} — withdrawal resolved (mocked escape; no pursuit)")
            self._append(Phase.MORALE, event.kind,
                         self._actors[subject.actor_ids[0]].side_id,
                         subject.actor_ids[0] if len(subject.actor_ids) == 1 else None,
                         {"morale_event_id": event.seq,
                          "source_event_id": event.source_event_id,
                          "subject_id": subject.subject_id,
                          "trigger_id": event.trigger_id,
                          **event.details,
                          **({"morale_display_text": display} if display is not None else {})},
                         msg)

    def _observe_morale(self, source_event_id: str) -> None:
        if self._morale is None:
            return
        try:
            events = self._morale.observe(source_event_id, self._morale_facts())
            self._record_morale_events(events)
        except (MoraleError, FixedRollsExhausted, FixedRollOutOfRange, InvalidRollSource):
            # A first check may already have passed before a second check
            # ran out of dice: preserve those verified results exactly once.
            self._record_morale_events(self._morale.journal())
            # Damage/verified state is already committed; never invent a morale
            # result when selected dice/authoritative status are unavailable.
            self._blocked_reason = "Due morale resolution requires a valid source"
            self._append(Phase.MORALE, "MORALE_SOURCE_UNAVAILABLE", None, None,
                         {"status": "BLOCKED", "no_fabricated_morale_result": True})

    def _reconcile_sourced_group_morale(
            self, source_event_id: str,
            group_decisions: Mapping[str, ModifierDecision] | None) -> None:
        """Interpret any verified group death using source narrative, without a new roll.

        The score update is performed BEFORE the existing normal morale
        observe(), so the same verified first-death event (if normally due)
        uses the new score without an additional unscheduled check.
        """
        if (self._morale is None or self._condition_state is None):
            return
        for force in self.definition.opposing_forces:
            for group in force.groups:
                key = (group.group_id, source_event_id)
                if key in self._morale_leadership_events:
                    continue
                # A verified death is only an occasion to reconsider
                # source-defined morale; the LLM decides if ANY score change
                # exists. The engine has no concept of leader/chieftain/etc.
                dead_members = tuple(aid for aid in group.member_actor_ids
                    if self._hp[aid] == 0 and any(
                        c.code == "DEAD" for c in
                        self._condition_state.get_active(aid).active))
                if not dead_members:
                    continue
                actor_id = dead_members[0]
                event_id = ("morale." + source_event_id + "." + group.group_id)[:127]
                internal = CombatCommand(
                    event_id,self.session_id,actor_id,self._version,
                    "INTERNAL_VERIFIED_LEDGER","MORALE_RECHECK",None)
                try:
                    # Group rules were interpreted upstream by the specialist
                    # Combat Agent. Missing narrative response is a ruling
                    # when this encounter requires sourced modifiers.
                    decision = (group_decisions or {}).get(group.group_id)
                    if decision is None:
                        if self._modifier_required:
                            raise ModifierError("Missing Combat Agent group modifier decision")
                        continue
                    context = decision.context
                    if (not isinstance(context,ModifierContext)
                            or context.event_id != event_id
                            or context.event_kind != "MORALE_RECHECK"
                            or context.actor_id != actor_id
                            or context.group_id != group.group_id
                            or context.target_id is not None
                            or context.encounter_id != self.definition.encounter_id
                            or context.state_version != self._version
                            or context.round_index != self._round
                            or context.rules_profile_ref != self.profile.profile_id):
                        raise ModifierError("Unverified group modifier context")
                    if (not isinstance(decision,ModifierDecision)
                            or decision.context != context
                            or decision.status == "NEEDS_RULING"):
                        raise ModifierError("Leadership interpretation requires ruling")
                    validate_modifier_decision(decision)
                    if decision.review:
                        self._append(Phase.MORALE,"MODIFIER_SEMANTIC_REVIEW",
                                     None,actor_id,{"source_event_id":event_id,
                                      "review":decision.review,"player_visible":False})
                    if decision.status == "APPLY":
                        effects = decision.effects
                        if (len(effects) != 1
                                or effects[0].operation != "MORALE_SCORE"):
                            raise ModifierError("One source-certified score replacement required")
                        old=self._morale.current_score(group.group_id)
                        if old != effects[0].amount:
                            evt=self._morale.set_verified_score(
                                group.group_id,effects[0].amount,
                                source_event_id,effects[0].source_id)
                            self._record_morale_events((evt,))
                    self._morale_leadership_events.add(key)
                except (ModifierError, MoraleError, ValueError, TypeError):
                    self._blocked_reason = "Verified leadership modifier requires a ruling"
                    self._append(Phase.MORALE,"MORALE_MODIFIER_SOURCE_UNAVAILABLE",
                                 None,None,{"source_event_id":source_event_id,
                                           "group_id":group.group_id,"status":"BLOCKED"})
                    return
                except Exception:
                    self._blocked_reason = "Leadership model unavailable"
                    self._append(Phase.MORALE,"MORALE_MODIFIER_SOURCE_UNAVAILABLE",
                                 None,None,{"source_event_id":source_event_id,
                                           "group_id":group.group_id,"status":"BLOCKED"})
                    return

    def reconcile_verified_morale_conditions(
            self, source_event_id: str,
            *, group_decisions: Mapping[str, ModifierDecision] | None = None) -> tuple:
        """Trusted internal integration with DES-006 condition ledger only.

        An arbitrary player-requested status map cannot cause a morale roll;
        the source event must exist in the authoritative ConditionStateService.
        """
        with self._lock:
            if self._morale is None or not isinstance(self._condition_state, ConditionStateService):
                raise CombatError("A trusted verified condition ledger is required")
            ledger = self._condition_state.snapshot()
            if source_event_id not in ledger.source_event_ids:
                raise CombatError("No matching verified condition-source event")
            if source_event_id in self._morale_condition_ids:
                return self._morale.journal()
            self._reconcile_sourced_group_morale(source_event_id,group_decisions)
            if self._blocked_reason:
                return self._morale.journal()
            self._observe_morale(source_event_id)
            self._morale_condition_ids.add(source_event_id)
            # A verified condition can invalidate an already-offered action.
            # Future decisions must be based on freshly resolved actor status.
            self._pending = None
            if not self._blocked_reason:
                self._check_outcome()
            return self._morale.journal()

    def inspect_retainer_danger_order(self, source_event_id: str, subject_id: str) -> dict[str, Any]:
        """Explicitly mocked first trigger; never rolls or consumes an allowance."""
        with self._lock:
            if self._morale is None:
                raise CombatError("Morale disabled")
            event = self._morale.inspect_retainer_order(source_event_id, subject_id)
            self._record_morale_events((event,))
            # This advisory check is NOT a player ACTION, movement or dice roll.
            return {"kind": event.kind, "source_event_id": event.source_event_id,
                    "subject_id": event.subject_id, **deepcopy(event.details)}

    @traced("command")
    def submit(self, command: CombatCommand) -> dict[str, Any]:
        with self._lock:
            pending = self._pending
            if not isinstance(command, CombatCommand) or pending is None or self._blocked_reason or self._outcome:
                raise CombatError("No valid pending combat decision")
            if not isinstance(command.command_id, str) or re.fullmatch(r"[A-Za-z0-9][\w.:-]{0,127}", command.command_id) is None:
                raise CombatError("Invalid command identifier")
            if type(command.expected_version) is not int:
                raise CombatError("Invalid expected state version")
            if command.command_id in self._processed_ids:
                raise CombatError("Duplicate command")
            if command.session_id != self.session_id or command.expected_version != self._version:
                raise CombatError("Foreign session or stale state version")
            if command.decision_token != pending.token or command.actor_id != pending.actor_id:
                raise CombatError("Wrong actor or stale decision token")
            if command.kind not in ("ATTACK_MELEE", "ATTACK_MISSILE", *NO_WEAPON):
                raise CombatError("Unsupported/ambiguous combat action; no rule effect")
            actor = self._actors[command.actor_id]
            if self._round_intentions is not None and self._declared[command.actor_id].action != command.kind:
                raise CombatError("Action differs from verified round intention")
            if command.kind in MAGIC_ACTIONS:
                if self._active_phase is not Phase.MAGIC:
                    raise CombatError("No verified spell order")
                return self._submit_magic(command, pending, actor)
            if command.kind == "ATTACK_MISSILE":
                if self._active_phase is not Phase.MISSILE or self._missile_scene is None:
                    raise CombatError("No verified missile intention")
                return self._submit_missile(command, pending, actor)
            if command.kind == "HOLD":
                if command.target_id is not None:
                    raise CombatError("Hold has no target")
                before = self._version
                self._version += 1
                self._processed_ids.add(command.command_id)
                self._pending = None
                hold_message=(f"{actor.display_name} takes no attack" if (self._round,command.actor_id) in self._movement_done
                              else f"{actor.display_name} holds position")
                held_off, unable = [], None
                if actor.side_id != self._party and self.effects is not None:
                    # DES-001.4.2: a foe that stands there because magic leaves it nothing to do. The players are told so.
                    held_off, unable = self._held_off_from(command.actor_id), self.effect_denial(command.actor_id, "ATTACK_MELEE")
                if not self._player_visible(actor):
                    # DES-018.2.3: in the dark a combatant the party cannot see does not appear in the public log, even to
                    # say it did nothing. Its hold stays in the private journal (event, reason and command id).
                    hold_message=None
                hold_reason=("DECLARED_TACTICAL_HOLD" if command.actor_id in self._accepted_tactics else
                             "DECLARED_MOVE_ONLY" if (self._round,command.actor_id) in self._movement_done else "DECLARED_HOLD")
                if hold_message is not None and (held_off or unable is not None):
                    hold_message = (self._kept_from(command.actor_id, held_off) if held_off else
                                    f"{actor.display_name} cannot attack{self._own_state(unable)}")
                elif hold_message is not None and self._movement_enabled and command.actor_id in self._accepted_tactics:
                    hold_message += " (declared tactical hold)"
                held_off = self._held_off_record(held_off)
                if self._simultaneous:
                    self._simultaneous_effects.append({
                        "kind": "HOLD", "hold_reason":hold_reason, "actor_id": actor.encounter_actor_id,
                        "command_id": command.command_id,
                        "public_message": hold_message, **held_off,
                    })
                    self._append(Phase.MELEE, "SIMULTANEOUS_ACTION_STAGED", actor.side_id,
                                 actor.encounter_actor_id,
                                 {"command_id": command.command_id, "kind": "HOLD",
                                  "pending_round_resolution": True}, before=before)
                else:
                    self._append(Phase.MELEE, "ACTION_HELD", actor.side_id, actor.encounter_actor_id,
                                 {"command_id": command.command_id, "status": "NO_ATTACK", **({"reason":hold_reason} if self._movement_enabled else {}), **held_off},
                                 hold_message, before=before)
                return {"kind": "HOLD", "version": self._version}
            if (command.target_id not in pending.allowed_targets
                    or not self._melee_eligible(command.actor_id, command.target_id)):
                raise CombatError("Invalid, unavailable or non-engaged target")
            target = self._actors[command.target_id]
            escaped = self._morale.escaped_actor_ids if self._morale else frozenset()
            if (self._hp[actor.encounter_actor_id] <= 0 or self._hp[target.encounter_actor_id] <= 0
                    or actor.encounter_actor_id in escaped or target.encounter_actor_id in escaped):
                raise CombatError("Attacker or target is incapacitated or withdrawn")
            # Full legality of numeric lookups is verified BEFORE any dice are
            # consumed. Fixed queue failures also leave state and ledger alone.
            try:
                selected = (declared_actor(actor, self._declared[command.actor_id].weapon_ref)
                            if self._missile_scene is not None or self._managed_rounds else actor)
                weapon = resolve_wielded_weapon(self.provider, selected, self.profile)
                if weapon.attack_mode == "missile":
                    raise UnsupportedRule("Missile device cannot be used as melee weapon")
                weapon_ref = weapon.weapon_id
                validate_shield(actor, weapon.hands_required, self.provider)
                if weapon.hands_required == 2 and self._round_intentions is None and not self._opening:
                    raise UnsupportedRule("Two-handed attack requires pre-initiative declaration")
                defender_ac, ac_items = self.defence_against(target, command.actor_id, "ATTACK_MELEE")
                adjusted = self._attack_adjustments(command.actor_id, command.target_id, "ATTACK_MELEE")
                required, table_ref = self.provider.attack_target(actor, defender_ac)
                hit_bonus = self.provider.strength_modifier(actor, "MELEE_TO_HIT")
                damage_bonus = self.provider.strength_modifier(actor, "MELEE_DAMAGE")
            except UnsupportedRule as exc:
                raise CombatError(str(exc)) from None
            d20 = self.dice.attack[actor.encounter_actor_id]
            damage_die = self.dice.damage[actor.encounter_actor_id]
            if damage_die.sides != weapon.sides:
                raise CombatError("Selected damage die does not match source-approved weapon")
            # The specialist Combat Agent has already interpreted the source
            # narrative and handed us a typed, provenance-bound decision.
            # There is NO model policy, prompt, or species logic in this engine.
            modifier_decision = command.modifier_decision
            modifier_plan: ModifierPlan | None = None
            if self._modifier_required:
                if not isinstance(modifier_decision, ModifierDecision):
                    raise CombatError("Combat Agent modifier decision required")
                try:
                    context=modifier_decision.context
                    if (not isinstance(context, ModifierContext)
                            or context.event_kind != "MELEE_ATTACK"
                            or context.event_id != command.command_id
                            or context.actor_id != actor.encounter_actor_id
                            or context.target_id != target.encounter_actor_id
                            or context.encounter_id != self.definition.encounter_id
                            or context.state_version != self._version
                            or context.round_index != self._round
                            or context.rules_profile_ref != self.profile.profile_id
                            or modifier_decision.status == "NEEDS_RULING"):
                        raise ModifierError("Missing or stale trusted modifier")
                    expected_baseline=(
                        ("MELEE_TO_HIT",hit_bonus.amount,hit_bonus.source_id),
                        ("MELEE_DAMAGE",damage_bonus.amount,damage_bonus.source_id))
                    if context.baseline_modifiers != expected_baseline:
                        raise ModifierError("Baseline modifiers changed or were omitted")
                    if modifier_decision.contract in ("melee-v4","batch-v1") and (
                            context.attacker != actor or context.target != target):
                        raise ModifierError("Actor or target snapshot changed")
                    validate_modifier_decision(modifier_decision)
                    for contribution in modifier_decision.effects:
                        if contribution.operation == "ATTACK_BAND":
                            if (actor.origin is not Origin.CREATURE or
                                    actor.monster_hd_ref not in (
                                        f"owner.HD{contribution.amount}",
                                        str(contribution.amount))):
                                raise ModifierError("Attack row contradicts verified roster")
                    modifier_plan = self._modifier_ledger.prepare(modifier_decision)
                except (ModifierError, TypeError, ValueError):
                    raise CombatError("Modifier source or context unavailable") from None
            elif modifier_decision is not None:
                raise CombatError("Unrequested modifier payload for baseline encounter")
            special_hit = modifier_plan.total("MELEE_TO_HIT") if modifier_plan else 0
            special_damage = modifier_plan.total("MELEE_DAMAGE") if modifier_plan else 0
            effect_hit = sum(a.amount for a in adjusted if a.roll == "TO_HIT")
            effect_damage = sum(a.amount for a in adjusted if a.roll == "DAMAGE")
            # For fixed queue the d20 is consumed first, and the damage die is
            # requested ONLY after an actual hit, never on miss.
            raw_hit = self.roller.roll(d20, roll_id=f"{self.session_id}:r{self._round}:hit:{command.command_id}",
                                       correlation_id=command.command_id)
            modified = raw_hit.face + hit_bonus.amount + special_hit + effect_hit
            hit = modified >= required
            raw_damage: RawDieResult | None = None
            damage = 0
            if hit:
                # If this source is exhausted, no HP, version or event changes.
                raw_damage = self.roller.roll(damage_die, roll_id=f"{self.session_id}:r{self._round}:damage:{command.command_id}",
                                              correlation_id=command.command_id)
                damage = max(0, raw_damage.face + damage_bonus.amount + special_damage + effect_damage)
            before = self._version
            hp_before = self._hp[target.encounter_actor_id]
            hp_after = max(0, hp_before - damage)
            # DES-001.4.2: a state of the target can let one blow with some weapons kill outright (from that state's own text).
            killing = (self.casting.killing_blow(target.encounter_actor_id, weapon_ref)
                       if hit and self.casting is not None else None)
            if killing is not None:
                hp_after = 0
            if modifier_plan is not None:
                # A one-use damage modifier is not consumed on a miss.
                self._modifier_ledger.commit(
                    modifier_plan, rolled_operations=(
                        ("MELEE_TO_HIT", "MELEE_DAMAGE") if hit else ("MELEE_TO_HIT",)))
            if not self._simultaneous:
                self._hp[target.encounter_actor_id] = hp_after
                if hp_before>0 and hp_after==0:
                    self._refresh_dead_occupancy()
            self._version += 1
            self._processed_ids.add(command.command_id)
            self._pending = None
            details = {
                "command_id": command.command_id, "target_id": target.encounter_actor_id,
                "weapon_id": weapon_ref, "weapon_rule_ref": weapon.rule_id,
                "weapon_rule_version": weapon.rule_version, "weapon_origin": weapon.origin,
                "hit_table_rule_ref": table_ref, "defender_ac": defender_ac,
                "ac_components": [asdict(x) for x in ac_items],
                "hit_roll": self._raw(raw_hit), "hit_modifier": asdict(hit_bonus),
                "modified_hit": modified, "needed_hit": required, "hit": hit,
                "damage_roll": self._raw(raw_damage) if raw_damage else None,
                "damage_modifier": asdict(damage_bonus) if hit else None,
                "damage": damage, "hp_before": hp_before, "hp_after": hp_after,
                "modifier_interpretation": (
                    {"source_event_id": command.command_id,
                     "status": modifier_decision.status,
                     "reason": modifier_decision.reason,
                     "contract": modifier_decision.contract,
                     "semantic_review": modifier_decision.review,
                     "source_versions": {b.source_id:b.source_version for b in modifier_decision.context.bundles},
                     "rules_profile_ref": modifier_decision.context.rules_profile_ref,
                     "state_version": modifier_decision.context.state_version,
                     "fact_snapshot": dict(modifier_decision.context.facts),
                     "roll_type": "MELEE_ATTACK",
                     "actor_id": actor.encounter_actor_id,
                     "target_id": target.encounter_actor_id,
                     "contributions": [asdict(m) for m in modifier_plan.effects],
                     "special_hit": special_hit, "special_damage": special_damage}
                    if modifier_decision is not None else None),
                "rules_profile_ref": self.profile.profile_id,
                "house_rule_overlays": list(self.profile.house_rule_overlays),
            }
            if adjusted:
                details["effect_adjustments"] = [asdict(a) for a in adjusted]
            if killing is not None:
                details["killing_blow"] = {"effect_id": killing[0], "passage": killing[1]}
            ours = actor.side_id == self._party
            details["calculation"] = {
                **{name: [*([modifier(ability.amount, "Strength", known=ours)] if ability.amount else []),
                          *(modifier(m.amount, m.source_excerpt, known=False)
                            for m in (modifier_plan.effects if modifier_plan else ()) if m.operation == operation and m.amount),
                          *self._from_effects(adjusted, roll)]
                   for name, ability, operation, roll in (("to_hit", hit_bonus, "MELEE_TO_HIT", "TO_HIT"),
                                                          ("damage", damage_bonus, "MELEE_DAMAGE", "DAMAGE"))},
                "armour_class": self._armour_record(target, defender_ac, ac_items)}
            if self.condition_runtime is not None:
                details["private_original_player_text"] = command.original_player_text
                details["private_correlation_id"] = command.correlation_id or command.command_id
            msg = f"{actor.display_name} {'hits' if hit else 'misses'} {target.display_name}"
            if hit:
                msg += f" for {damage} damage"
            # An undiscovered opponent's identity/action is private until the
            # encounter knowledge owner reveals it; no public backdoor through
            # the otherwise complete trusted controller journal.
            if not self._player_visible(actor) or not self._player_visible(target):
                msg = None
            # What the party may still be told when the attacker is unseen and the blow landed (None otherwise).
            unseen = self._unseen_damage_notice(actor, target, hit, damage)
            if msg is not None:
                display = self._attack_display_context(actor, target, hit, damage, weapon_ref=weapon_ref)
                if display is not None:
                    details["attack_display_context"] = display
            if self._simultaneous:
                # Raw dice and rules arithmetic are complete; HP is held for
                # the simultaneous batch. Never tell the caller a final HP
                # state or winner before every eligible combatant can respond.
                self._simultaneous_effects.append({
                    "kind": "ATTACK_MELEE", "command_id": command.command_id,
                    "actor_id": actor.encounter_actor_id,
                    "target_id": target.encounter_actor_id, "damage": damage,
                    "details": details, "public_message": msg, "unseen_notice": unseen,
                    **({"killing_blow": True} if killing is not None else {}),
                })
                self._append(Phase.MELEE, "SIMULTANEOUS_ACTION_STAGED", actor.side_id,
                             actor.encounter_actor_id,
                             {"command_id": command.command_id, "kind": "ATTACK_MELEE",
                              "target_id": target.encounter_actor_id,
                              "pending_round_resolution": True}, before=before)
                return {"kind": "ATTACK_MELEE", "hit": hit, "damage": damage,
                        "target_id": target.encounter_actor_id, "version": self._version,
                        "outcome": None, "pending_simultaneous_resolution": True}
            self._append(Phase.MELEE, "MELEE_RESOLVED", actor.side_id,
                         actor.encounter_actor_id, details, msg, before=before)
            resolved = self._events[-1]
            if unseen is not None:
                self._append_unseen_damage(resolved, target, unseen, damage, delivery="MELEE", simultaneous=False,
                                           fell=hp_before > 0 and hp_after == 0, before=before)
            self._after_committed_melee(resolved)
            self._effects_after_attack(resolved)
            if hp_before != hp_after and not self._blocked_reason:
                self._observe_morale(f"combat{len(self._events)}")
            if not self._blocked_reason:
                self._check_outcome()
            return {"kind": "ATTACK_MELEE", "hit": hit, "damage": damage,
                    "target_id": target.encounter_actor_id, "version": self._version,
                    "outcome": self._outcome}

    def _submit_missile(self, command: CombatCommand, pending: Decision, actor: Combatant) -> dict[str, Any]:
        """Same command/session/decision gate as melee; no persistent resource writes."""
        if command.modifier_decision is not None or command.target_id not in pending.allowed_targets:
            raise CombatError("Invalid missile target or unsupported modifier")
        target = self._actors[command.target_id]
        if not self._missile_eligible(command.actor_id, command.target_id):
            raise CombatError("Missile target no longer eligible")
        escaped = self._morale.escaped_actor_ids if self._morale else frozenset()
        if (self._hp[command.actor_id] <= 0 or self._hp[command.target_id] <= 0
                or command.actor_id in escaped or command.target_id in escaped):
            raise CombatError("Attacker or target unavailable")
        intent = self._declared[command.actor_id]
        key = (command.actor_id, intent.weapon_ref)
        try:
            weapon = resolve_wielded_weapon(self.provider, declared_actor(actor, intent.weapon_ref), self.profile)
            validate_shield(actor, weapon.hands_required, self.provider)
            fact, cover, band, range_modifier = self._current_shot_facts(
                command.actor_id,command.target_id,intent.weapon_ref)
            dex = dexterity(actor, self.provider)
            ac, ac_items = self.defence_against(target, command.actor_id, "ATTACK_MISSILE")
            adjusted = self._attack_adjustments(command.actor_id, command.target_id, "ATTACK_MISSILE")
            required, table_ref = self.provider.attack_target(actor, ac)
            damage_die = self.dice.damage[command.actor_id]
            if damage_die.sides != weapon.sides or self._ammo.get(key, 0) <= 0:
                raise UnsupportedRule("Missing selected missile die or ammunition")
        except UnsupportedRule as exc:
            raise CombatError(str(exc)) from None
        effect_hit = sum(a.amount for a in adjusted if a.roll == "TO_HIT")
        effect_damage = sum(a.amount for a in adjusted if a.roll == "DAMAGE")
        total_modifier = dex.amount + range_modifier + cover.penalty + effect_hit
        before = self._version
        try:
            raw_hit = self.roller.roll(self.dice.attack[command.actor_id],
                roll_id=f"{self.session_id}:r{self._round}:hit:{command.command_id}", correlation_id=command.command_id)
            modified = raw_hit.face + total_modifier
            hit = modified >= required
            raw_damage = self.roller.roll(damage_die,
                roll_id=f"{self.session_id}:r{self._round}:damage:{command.command_id}", correlation_id=command.command_id) if hit else None
        except (FixedRollsExhausted, FixedRollOutOfRange, InvalidRollSource):
            self._blocked_reason = "Missile dice unavailable; inspect source before retry"
            self._append(Phase.MISSILE, "MISSILE_SOURCE_UNAVAILABLE", actor.side_id, command.actor_id,
                         {"player_visible": False, "command_id": command.command_id})
            raise CombatError(self._blocked_reason) from None
        damage = max(0, raw_damage.face + effect_damage) if raw_damage else 0
        hp_before = self._hp[command.target_id]
        hp_after = max(0, hp_before - damage)
        ammo_before = self._ammo[key]
        self._ammo[key] -= 1
        self._report_munitions()
        self._version += 1
        self._processed_ids.add(command.command_id)
        self._pending = None
        details = {
            "command_id": command.command_id, "target_id": command.target_id,
            "weapon_id": weapon.weapon_id, "weapon_rule_ref": weapon.rule_id,
            "weapon_rule_version": weapon.rule_version, "weapon_origin": weapon.origin,
            "hit_table_rule_ref": table_ref, "defender_ac": ac,
            "ac_components": [asdict(x) for x in ac_items],
            "hit_roll": self._raw(raw_hit), "modified_hit": modified,
            "needed_hit": required, "hit": hit, "damage": damage,
            "damage_roll": self._raw(raw_damage) if raw_damage else None,
            "hit_modifier": asdict(ModifierContribution(SOURCE, "MISSILE_TO_HIT", total_modifier, SOURCE)),
            "hit_components": [asdict(dex),
                asdict(ModifierContribution(SOURCE, "MISSILE_RANGE", range_modifier, "BASIC83-PM59-RANGE")),
                asdict(ModifierContribution(self._missile_scene.source_ref, "MISSILE_COVER", cover.penalty, "BASIC83-PM60-COVER")),
                *(asdict(ModifierContribution(a.source_ref, "ACTIVE_EFFECT", a.amount, f"ActiveEffect:{a.effect_id}"))
                  for a in adjusted if a.roll == "TO_HIT")],
            "damage_modifier": asdict(ModifierContribution(SOURCE, "MISSILE_DAMAGE", effect_damage, SOURCE)) if hit else None,
            "distance_ft": fact.distance_ft, "range_band": band, "graph_snapshot_version": fact.graph_snapshot_version,
            "line_of_sight": fact.has_line_of_sight, "cover_penalty": cover.penalty,
            "target_immobile": cover.target_immobile, "shooter_engaged_in_melee": False,
            "hp_before": hp_before, "hp_after": hp_after,
            "ammunition": {"before": ammo_before, "after": self._ammo[key],
                           "scope": "MOCK_ENCOUNTER_ONLY", "source_ref": self._missile_scene.source_ref},
            "rules_profile_ref": self.profile.profile_id, "delay_sources": list(intent.delay_sources),
            "private_correlation_id": command.correlation_id or command.command_id,
            "private_original_player_text": command.original_player_text,
        }
        if adjusted:
            details["effect_adjustments"] = [asdict(a) for a in adjusted]
        details["calculation"] = {
            "to_hit": [*([modifier(dex.amount, "Dexterity", known=actor.side_id == self._party)] if dex.amount else []),
                       *([modifier(range_modifier, f"{band.lower()} range")] if range_modifier else []),
                       *([modifier(cover.penalty, "cover")] if cover.penalty else []), *self._from_effects(adjusted, "TO_HIT")],
            "damage": self._from_effects(adjusted, "DAMAGE"), "armour_class": self._armour_record(target, ac, ac_items)}
        self._shot_record(command.actor_id, command.target_id, {"outcome": "RESOLVED", **{k: details[k] for k in (
            "weapon_id", "distance_ft", "range_band", "line_of_sight", "cover_penalty", "target_immobile",
            "shooter_engaged_in_melee", "hit_roll", "hit_components", "modified_hit", "needed_hit", "hit", "damage",
            "ammunition", "delay_sources")}})
        msg = f"{actor.display_name} {'hits' if hit else 'misses'} {target.display_name} with {weapon.weapon_id}"
        if hit:
            msg += f" for {damage} damage"
        if not all(self._player_visible(a) for a in (actor, target)):
            msg = None
        unseen = self._unseen_damage_notice(actor, target, hit, damage)
        if msg is not None:
            display = self._attack_display_context(actor, target, hit, damage, weapon_ref=weapon.weapon_id, missile=True)
            if display is not None:
                details["attack_display_context"] = display
        if self._simultaneous:
            self._simultaneous_effects.append({"kind": "ATTACK_MISSILE", "command_id": command.command_id,
                "actor_id": command.actor_id, "target_id": command.target_id, "damage": damage,
                "details": details, "public_message": msg, "unseen_notice": unseen})
            self._append(Phase.MISSILE, "SIMULTANEOUS_ACTION_STAGED", actor.side_id, command.actor_id,
                         {"command_id": command.command_id, "kind": command.kind,
                          "target_id": command.target_id, "pending_round_resolution": True}, before=before)
        else:
            self._hp[command.target_id] = hp_after
            if hp_before>0 and hp_after==0:
                self._refresh_dead_occupancy()
            self._append(Phase.MISSILE, "MISSILE_RESOLVED", actor.side_id, command.actor_id, details, msg, before=before)
            shot = self._events[-1]
            if unseen is not None:
                self._append_unseen_damage(self._events[-1], target, unseen, damage, delivery="MISSILE",
                                           simultaneous=False, fell=hp_before > 0 and hp_after == 0, before=before)
            self._effects_after_attack(shot)
            if hp_after != hp_before:
                self._observe_morale(f"combat{len(self._events)}")
            if not self._blocked_reason:
                self._check_outcome()
        result = {"kind": command.kind, "hit": hit, "damage": damage,
                  "target_id": command.target_id, "version": self._version, "outcome": self._outcome}
        if self._simultaneous:
            result["pending_simultaneous_resolution"] = True
        return result

    def public_transcript(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(e.public_message for e in self._events if e.public_message)

    def out_of_sight(self) -> dict[str, str]:
        """Opponents that the party has seen in this battle and cannot see now, by id: their names, and nothing else."""
        with self._lock:
            return {i: a.display_name for i, a in self._actors.items() if i in self._seen_by_party and not self._player_visible(a)}

    def player_view(self) -> dict[str, Any]:
        """Allowlist only; hidden monster HP, AC, traits and tactics omitted."""
        with self._lock:
            shown = []
            for actor in self.definition.members:
                if not self._player_visible(actor):
                    continue
                obj = {"actor_id": actor.encounter_actor_id,
                       "name": actor.display_name, "side_id": actor.side_id}
                if actor.side_id == self._party:
                    obj["hp_current"] = self._hp[actor.encounter_actor_id]
                    obj["hp_max"] = actor.hp_max
                else:
                    obj["defeated"] = self._hp[actor.encounter_actor_id] == 0
                    if self._morale is not None:
                        obj["withdrawn"] = actor.encounter_actor_id in self._morale.escaped_actor_ids
                if self.condition_runtime is not None:
                    obj["conditions"] = list(self.condition_runtime.player_safe_codes(actor.encounter_actor_id))
                shown.append(obj)
            self._seen_by_party.update(row["actor_id"] for row in shown)
            return {"encounter_id": self.definition.encounter_id,
                    "session_id": self.session_id, "version": self._version,
                    "round_index": self._round, "outcome": self._outcome,
                    "simultaneous_exchange_pending": self._simultaneous,
                    "actors": shown, "transcript": list(self.public_transcript()),
                    "status": self.status().value}

    def _player_character_statistics(self, actor: Combatant) -> dict[str, Any]:
        """Own-character statistics, projected from the current engine rules.

        Called under the engine lock. Never sum AC, inspect opponent rules or
        reveal private rule/source identifiers. An unavailable value is omitted.
        """
        if actor.origin is not Origin.CHARACTER:
            return {}
        result: dict[str, Any] = {}
        abilities = {}
        for ability in ("STR", "INT", "WIS", "CON", "DEX", "CHA"):
            try:
                abilities[ability] = effective_ability_score(actor, ability)[0]
            except UnsupportedRule:
                continue
        if abilities:
            result["effective_abilities"] = abilities
        try:
            ac, entries = self.provider.effective_ac(actor, self.profile)
        except UnsupportedRule:
            return result
        final = actor.armor_class_source is not None
        result["armor_class"] = {"value": ac, "basis": "final" if final else "derived",
                                 "contributions": self._armour_parts(actor, entries)}
        if changed := self.armour_class_in_effect(actor.encounter_actor_id):
            result["armor_class"]["in_effect"] = changed
        return result

    def _selected_weapon_ref(self, actor: Combatant) -> str | None:
        """Currently wielded item reference; the single source for player reads.

        In the missile fixture the verified round declaration can change the
        weapon without changing the immutable loadout. Called under the lock.
        """
        intent = self._declared.get(actor.encounter_actor_id)
        if intent is None and self._managed_rounds:
            intent = self._previous_declared.get(actor.encounter_actor_id)
        return (self._wielded_refs[actor.encounter_actor_id] if self._managed_rounds
                else intent.weapon_ref if self._missile_scene is not None
                and intent is not None and intent.action in ("ATTACK_MELEE", "ATTACK_MISSILE")
                else actor.selected_weapon_ref)

    def geoviewer_scene(self) -> dict[str, Any]:
        """DES-018.2.2 player-safe battlefield facts for the browser GeoViewer.

        Read-only: one coherent engine/graph version under the engine lock.
        """
        from .geoviewer import build_scene
        with self._lock:
            return build_scene(self)

    def player_query_actors(self) -> tuple[dict[str, Any], ...]:
        """Scoped read projection; own character statistics and verified weapon.

        Follow the same selected-weapon contract as actual melee resolution.
        Legacy fixtures retain their first-equipped fallback. Never reveal opponent gear.
        """
        with self._lock:
            shown = self.player_view()["actors"]
            own = {a.encounter_actor_id: a for a in self.definition.party.members}
            for row in shown:
                actor = own.get(row["actor_id"])
                if actor is None:
                    continue
                row.update(self._player_character_statistics(actor))
                # Recorded party equipment only, never a complete inventory.
                # A confirmed fixture loadout authorizes its listed equipment;
                # otherwise expose only explicitly owner-approved item records.
                known, ammunition = {}, []
                for item in actor.equipped_items:
                    if (self.profile.fixture_loadout_confirmed
                            or item.verification.startswith("OWNER_APPROVED")):
                        left = self._ammo.get((actor.encounter_actor_id, item.item_ref))
                        thrown = left is not None and self._is_thrown(item.item_ref)
                        # A thrown weapon IS its own ammunition: what is left is what the character still carries.
                        if not thrown or left > 0:
                            known[item.label] = known.get(item.label, 0) + (left if thrown else 1)
                        if left is not None:
                            ammunition.append({"weapon": item.label, "remaining": left, "thrown": thrown})
                if ammunition:
                    row["ammunition"] = ammunition
                if self.casting is not None and self.casting.is_caster(actor.encounter_actor_id):
                    # DES-001.4.2: what can still be cast, not what was memorised at the start.
                    row["prepared_spells"] = list(self.casting.ready(actor.encounter_actor_id))
                    row["spells_can_be_cast_now"] = self.casting.setup.enabled
                    if kept := self.casting.kept_names(actor.encounter_actor_id):
                        row["kept_ready"] = list(kept)
                elif actor.prepared_spells:
                    row["prepared_spells"] = list(actor.prepared_spells)
                row["known_equipped_items"] = [
                    {"label": label, "count": count} for label, count in known.items()]
                if (not actor.equipped_items or row.get("hp_current", 0) <= 0
                        or "DEAD" in row.get("conditions", ())):
                    continue
                selected_ref = self._selected_weapon_ref(actor)
                item = next((i for i in actor.equipped_items if i.item_ref == selected_ref), None)
                if item is None or self._thrown_item_exhausted(actor.encounter_actor_id, selected_ref):
                    continue
                try:
                    selected = (declared_actor(actor, selected_ref)
                                if self._missile_scene is not None or self._managed_rounds else actor)
                    weapon = resolve_wielded_weapon(self.provider, selected, self.profile)
                    validate_shield(actor, weapon.hands_required, self.provider)
                except UnsupportedRule:
                    continue
                damage_die = self.dice.damage.get(actor.encounter_actor_id)
                if (weapon.weapon_id == item.item_ref and damage_die is not None
                        and damage_die.sides == weapon.sides):
                    row["wielded_weapon"] = item.label
            return tuple(shown)

    def export_jsonl(self, root: Path, *, name: str) -> Path:
        """Produce a deterministic local JSONL journal under a Git-ignored reports root.

        The explicit root is a trusted host-supplied repo path, never a value
        from player text. The basename cannot contain path separators/traversal.
        """
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name) is None:
            raise CombatError("Unsafe export artifact name")
        with self._lock:
            folder = Path(root).resolve() / "reports" / "combat-logs"
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / f"{name}.jsonl"
            if dest.exists():
                raise CombatError("Audit artifact already exists; refusing overwrite")
            # No restricted B1 source text/prompt bodies are stored here.
            lines = "".join(json.dumps(asdict(event), sort_keys=True, separators=(",", ":")) + "\n"
                            for event in self._events)
            dest.write_text(lines, encoding="utf-8", newline="\n")
            return dest


def canonical_dice_kit(definition: EncounterDefinition) -> DiceKit:
    """Explicit named *synthetic test dice* for the owner 3v3 fixture only."""
    if definition.encounter_id != "owner-canonical-3v3-synthetic":
        raise CombatError("Fixture-selected dice kit must be explicit for other encounters")
    profile = PrototypeReferenceProvider()
    approved = RuleProfile(house_rule_overlays=(FLAIL_RULE,))
    initiative = {s.side_id: Die(f"fixture-{s.side_id}-initiative-d6", 6, "white") for s in definition.sides}
    attack = {a.encounter_actor_id: Die(f"fixture-{a.encounter_actor_id}-attack-d20", 20, "gold") for a in definition.members}
    damage = {a.encounter_actor_id: Die(f"fixture-{a.encounter_actor_id}-damage-d{resolve_wielded_weapon(profile, a, approved).sides}",
                                        resolve_wielded_weapon(profile, a, approved).sides, "red") for a in definition.members}
    return DiceKit(initiative, attack, damage,
                   morale=(Die("fixture-morale-A-d6", 6, "white"),
                           Die("fixture-morale-B-d6", 6, "black")))