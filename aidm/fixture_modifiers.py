"""Trusted, immutable per-fixture ACTION melee context (DES-001.7.1/.7.12.1).

Assembled from reviewed catalogue/scene/party data at bootstrap, not from
player text, species constants, SQL calls during combat or model output.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from aidm.combat.modifiers import ModifierContext, ModifierError, RuleBundle
from aidm.combat.state import EncounterDefinition, Origin


@dataclass(frozen=True, slots=True)
class FixtureMeleePlan:
    actor_sources: tuple[tuple[str, str], ...]
    roles: tuple[tuple[str, str], ...]
    facts: tuple[tuple[str, bool], ...]
    scene: str
    bundles: tuple[RuleBundle, ...] = field(repr=False)

    def __post_init__(self) -> None:
        if (not isinstance(self.actor_sources, tuple) or not self.actor_sources
                or len(dict(self.actor_sources)) != len(self.actor_sources)
                or not isinstance(self.roles, tuple) or len(dict(self.roles)) != len(self.roles)
                or set(dict(self.roles)) != set(dict(self.actor_sources))
                or not isinstance(self.bundles, tuple) or not self.bundles
                or not isinstance(self.scene, str) or not self.scene.strip()
                or not isinstance(self.facts, tuple)):
            raise ModifierError("Incomplete reviewed fixture melee context")
        if any(not isinstance(b, RuleBundle) or b.source_status != "Approved" or b.test_only
               or b.general_description or b.special_encounter_features
               or not set(b.actor_ids).issubset(dict(self.actor_sources))
               for b in self.bundles):
            raise ModifierError("Fixture context requires approved combat-only sources")

    def validate(self, definition: EncounterDefinition, profile_ref: str) -> None:
        if dict(self.actor_sources) != {a.encounter_actor_id:a.source_ref for a in definition.members}:
            raise ModifierError("Reviewed modifier sources do not match encounter roster")
        for a in definition.members:
            bundles = self.for_actor(a.encounter_actor_id)
            if a.origin is Origin.CREATURE:
                matches = [b for b in bundles if b.source_id == a.source_ref
                           and b.source_field == "SpecialAttacksFeatures" and b.species]
                if len(matches) != 1:
                    raise ModifierError("Missing exact creature combat source")
            target = next((b for b in definition.members if b.side_id != a.side_id), None)
            if target is None:
                raise ModifierError("Missing opposing actor")
            ModifierContext("fixture-preflight", "MELEE_ATTACK", a.encounter_actor_id,
                target.encounter_actor_id, a.group_id, definition.encounter_id, 0,
                profile_ref, self.facts, bundles, self.roles, scene_narrative=self.scene,
                action_narrative="Selected melee weapon.", round_index=1,
                attacker=a, target=target)

    def for_actor(self, actor_id: str) -> tuple[RuleBundle, ...]:
        return tuple(b for b in self.bundles if actor_id in b.actor_ids)

    def __call__(self, command, engine) -> ModifierContext:
        if dict(self.actor_sources) != {a.encounter_actor_id:a.source_ref for a in engine.definition.members}:
            raise ModifierError("Fixture modifier roster mismatch")
        actor = next((a for a in engine.definition.members if a.encounter_actor_id == command.actor_id), None)
        if actor is None or command.kind != "ATTACK_MELEE" or command.target_id is None:
            raise ModifierError("Concrete reviewed melee action required")
        return ModifierContext(command.command_id, "MELEE_ATTACK", actor.encounter_actor_id,
            command.target_id, actor.group_id, engine.definition.encounter_id, engine.version,
            engine.profile.profile_id, self.facts, self.for_actor(actor.encounter_actor_id),
            self.roles, scene_narrative=self.scene, action_narrative="Selected melee weapon.",
            round_index=engine.round_index)
