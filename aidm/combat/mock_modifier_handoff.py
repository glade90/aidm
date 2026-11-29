"""DES-001.7.4 — MOCK precombat Encounter → Combat Agent narrative handoff.

This adapter deliberately does not query PEQUOD or identify any monster
species. Later Encounter work substitutes an authorised DB-backed assembler.
The same shape works for party actors, monsters, NPCs and novel creatures.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .engine import CombatCommand, CombatEngine
from .modifiers import ModifierContext, ModifierError, RuleBundle


@dataclass(frozen=True, slots=True)
class MockEncounterActorNarrative:
    """A precombat, per-actor snapshot of source-controlled descriptions."""
    actor_id: str
    source_id: str
    source_version: str
    general_description: str
    special_attacks_features: str
    special_encounter_features: str = ""
    role_narrative: str = ""
    source_status: str = "SourceChecked"
    test_only: bool = True

    def as_bundle(self) -> RuleBundle:
        return RuleBundle(
            self.source_id, self.source_version, self.special_attacks_features,
            (self.actor_id,), source_status=self.source_status,
            test_only=self.test_only,
            general_description=(self.general_description +
                (("\nCurrent combatant role: " + self.role_narrative)
                 if self.role_narrative else "")),
            special_encounter_features=self.special_encounter_features,
        )


class MockEncounterNarrativeHandoff:
    """Inject source descriptions + actual scene, no species or rule parsing.

    The object is assembled BEFORE combat (mocking future Encounter + PEQUOD).
    A callable supplies *current* scene narrative on each action, enabling
    weather, light, potion or spell changes without named Python predicates.
    """

    def __init__(self, actors: tuple[MockEncounterActorNarrative, ...], *,
                 scene_provider: Callable[[CombatEngine], str]) -> None:
        if not isinstance(actors, tuple) or not actors:
            raise ModifierError("Mock encounter must supply sourced actor narratives")
        if not callable(scene_provider):
            raise ModifierError("Encounter scene narrator is unavailable")
        if (any(not isinstance(a, MockEncounterActorNarrative) for a in actors)
                or len({a.actor_id for a in actors}) != len(actors)):
            raise ModifierError("Duplicate or invalid encounter source actor")
        self._actors = {actor.actor_id: actor for actor in actors}
        self._scene_provider = scene_provider

    def __call__(self, command: CombatCommand, engine: CombatEngine) -> ModifierContext:
        if command.actor_id not in self._actors:
            raise ModifierError("No precombat source for current actor")
        # The trusted current encounter roster fixes identity, not the LLM.
        actor = next((a for a in engine.definition.members
                      if a.encounter_actor_id == command.actor_id), None)
        if actor is None:
            raise ModifierError("Unverified encounter roster actor")
        source = self._actors[command.actor_id]
        scene = self._scene_provider(engine)
        if not isinstance(scene, str) or not scene.strip():
            raise ModifierError("Current encounter description missing")
        target = next((a for a in engine.definition.members
                       if a.encounter_actor_id == command.target_id), None)
        if command.target_id is not None and target is None:
            raise ModifierError("Unverified encounter target")
        return ModifierContext(
            command.command_id,
            "MELEE_ATTACK" if command.kind == "ATTACK_MELEE" else command.kind,
            command.actor_id,
            command.target_id, None, engine.definition.encounter_id,
            engine.version, engine.profile.profile_id,
            (), (source.as_bundle(),), (),
            scene_narrative=scene,
            action_narrative=f"{actor.display_name} attempts {command.kind} against "
                             f"{target.display_name}"
                             if command.target_id is not None else command.kind,
            round_index=engine.round_index,
        )
