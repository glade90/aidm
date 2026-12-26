"""AIDM-DES-018.2.3 — game-mode policy for light handling (what a mode permits, costs and consumes).

Purpose: Keep the rules of WHEN a light may be handled and WHAT that costs out of the general-purpose light ledger.
         The ledger knows what a source is and what an actor can physically do; this module knows what the current
         game mode (exploration, encounter, combat) lets an actor do right now and what it spends.
Usage:   rules = MODE_RULES[GameMode.COMBAT]
         allowed = permit(rules, combat_facts, latch)               # before anything is checked (when may anyone act?)
         refused = charge(rules, combat_facts, latch, kind, actor, now)    # after the command is otherwise legal
         if consumes_action(rules, kind): latch.spend(round, actor, kind, now)
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: extracted from the ledger (round latch, declaration
                               boundary, action consumption) so exploration time can no longer inherit a combat
                               restriction ("ACTION_ALREADY_USED" after an exploration turn).

Provisional rules (owner-approved first-increment timing, 22 Dec 2026; flagged HOUSE_ASSUMPTION until the rules owner
signs them off):
  * COMBAT      Light handling is legal only at the pre-initiative declaration boundary. Lighting, extinguishing,
                picking up, handing over and refuelling consume the actor's single action for the round; a voluntary
                drop is free. The round itself is accounted by the GameClock round event, never by a light action.
  * ENCOUNTER   Before initiative nothing is a round: no boundary, no action budget. A light action advances no clock.
  * EXPLORATION Same as an encounter, and it is the only mode in which an exploration turn may pass.
Every mode costs 0 seconds of its own: the GameClock moves only on verified round, turn and settlement events, and the
Bookkeeper never advances it. The numbers live in this table, in one place, so the rules owner can change them here.

The combat latch exists only while a combat is open. It is created when combat begins and discarded when it ends, and
each entry is stamped with the game second it was taken at, so an action allowance can never outlive the moment it was
granted: if any game time passes, the allowance is gone.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from aidm.illumination.ledger import CommandKind


class GameMode(str, Enum):
    EXPLORATION = "EXPLORATION"
    ENCOUNTER = "ENCOUNTER"
    COMBAT = "COMBAT"


@dataclass(frozen=True, slots=True)
class ModeRules:
    """One mode's light-handling rules, as data."""
    mode: GameMode
    requires_declaration_boundary: bool
    one_action_per_round: bool
    free_kinds: frozenset[CommandKind]        # kinds that never consume the round action
    time_cost_seconds: int                    # clock time one light action costs on its own (always 0; see module note)
    time_may_pass: bool                       # may an exploration turn complete in this mode?
    basis: str                                # HOUSE_ASSUMPTION until the rules owner signs it off
    summary: str


MODE_RULES: Mapping[GameMode, ModeRules] = MappingProxyType({
    GameMode.EXPLORATION: ModeRules(
        GameMode.EXPLORATION, False, False, frozenset(), 0, True, "HOUSE_ASSUMPTION",
        "Exploring: light can be handled at any time; no action budget; exploration turns (10 minutes) may pass."),
    GameMode.ENCOUNTER: ModeRules(
        GameMode.ENCOUNTER, False, False, frozenset(), 0, False, "HOUSE_ASSUMPTION",
        "Encounter, before initiative: light can be handled at any time; no action budget; no exploration time passes."),
    GameMode.COMBAT: ModeRules(
        GameMode.COMBAT, True, True, frozenset({CommandKind.DROP}), 0, False, "HOUSE_ASSUMPTION",
        "Combat: only at the declaration boundary; lighting, putting out, picking up, handing over and refuelling use "
        "the actor's action for the round; putting a light down is free."),
})


@dataclass(frozen=True, slots=True)
class CombatFacts:
    """What the combat engine tells the Bookkeeper about this moment. Only the engine can know it."""
    encounter_id: str
    round_index: int
    at_declaration_boundary: bool

    def __post_init__(self) -> None:
        if (not isinstance(self.encounter_id, str) or not self.encounter_id or type(self.round_index) is not int
                or self.round_index < 1 or type(self.at_declaration_boundary) is not bool):
            raise ValueError("Invalid combat facts")


@dataclass(frozen=True, slots=True)
class Permission:
    allowed: bool
    code: str = "OK"
    message: str = ""


OK = Permission(True)


class RoundLatch:
    """The combat-only action budget: one light action per actor per round, valid only for the moment it was taken."""

    def __init__(self, encounter_id: str) -> None:
        if not isinstance(encounter_id, str) or not encounter_id:
            raise ValueError("Invalid encounter id")
        self.encounter_id = encounter_id
        self._used: dict[tuple[int, str], tuple[str, int]] = {}

    def used(self, round_index: int, actor_id: str, now: int) -> str | None:
        """The kind of action the actor took this round, or None. An entry from another game second does not count."""
        found = self._used.get((round_index, actor_id))
        return found[0] if found is not None and found[1] == now else None

    def spend(self, round_index: int, actor_id: str, kind: str, now: int) -> None:
        self._used[(round_index, actor_id)] = (kind, now)

    def used_in_round(self, round_index: int, now: int) -> dict[str, str]:
        return {actor: kind for (rnd, actor), (kind, at) in sorted(self._used.items()) if rnd == round_index and at == now}

    def clear(self) -> None:
        self._used.clear()

    def entries(self) -> tuple[tuple[int, str, str, int], ...]:
        return tuple((r, a, k, t) for (r, a), (k, t) in sorted(self._used.items()))


def permit(rules: ModeRules, facts: CombatFacts | None, latch: RoundLatch | None) -> Permission:
    """Stage 1, before any rule is checked: may anyone handle a light in this mode at this moment?"""
    if not rules.requires_declaration_boundary:
        return OK
    if facts is None or latch is None:
        return Permission(False, "COMBAT_CONTEXT_MISSING", "Combat light handling needs the combat round context")
    if facts.encounter_id != latch.encounter_id:
        return Permission(False, "WRONG_ENCOUNTER", "That is not the encounter this expedition is fighting")
    if not facts.at_declaration_boundary:
        return Permission(False, "NOT_AT_DECLARATION_BOUNDARY",
                          "Light handling is only legal at the declaration boundary; no out-of-turn actions")
    return OK


def consumes_action(rules: ModeRules, kind: CommandKind) -> bool:
    return rules.one_action_per_round and kind not in rules.free_kinds


def charge(rules: ModeRules, facts: CombatFacts | None, latch: RoundLatch | None, kind: CommandKind,
           actor_id: str, now: int) -> Permission:
    """Stage 2, after the source and actor rules passed and before anything changes: can the actor pay for it?"""
    if not consumes_action(rules, kind):
        return OK
    if facts is None or latch is None:
        return Permission(False, "COMBAT_CONTEXT_MISSING", "Combat light handling needs the combat round context")
    if latch.used(facts.round_index, actor_id, now) is not None:
        return Permission(False, "ACTION_ALREADY_USED", "The actor has already used its action this round")
    return OK
