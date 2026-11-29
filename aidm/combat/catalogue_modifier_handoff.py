"""Read-only pinned DAVOS MonsterSnapshot -> trusted combat-only rule source."""
from __future__ import annotations
from aidm.catalogue import MonsterSnapshot
from .modifiers import ModifierContext, ModifierError, RuleBundle


def monster_source_id(snapshot: MonsterSnapshot) -> str:
    if not isinstance(snapshot,MonsterSnapshot):
        raise ModifierError("Pinned catalogue snapshot required")
    return "Rules.Monster:"+":".join(snapshot.identity)


def monster_bundle(snapshot: MonsterSnapshot, actor_id: str) -> RuleBundle:
    return RuleBundle(monster_source_id(snapshot),snapshot.record_date,
        snapshot.special_attacks_features,(actor_id,),
        source_status=snapshot.source_status,
        test_only=snapshot.source_status=="SourceChecked",
        species=snapshot.monster_name,source_field="SpecialAttacksFeatures")


class CatalogueMeleeHandoff:
    """Mock Encounter circumstances only; monster rules come from resolved snapshots."""
    def __init__(self, *, snapshots, roles, scene_provider, facts_provider=lambda engine:()):
        self._snapshots=dict(snapshots)
        self._roles=dict(roles)
        self._scene=scene_provider
        self._facts=facts_provider

    def __call__(self,command,engine):
        actor=next((a for a in engine.definition.members if a.encounter_actor_id==command.actor_id),None)
        snap=self._snapshots.get(command.actor_id)
        if actor is None or snap is None or actor.source_ref!=monster_source_id(snap):
            raise ModifierError("Encounter actor not bound to pinned catalogue version")
        return ModifierContext(command.command_id,"MELEE_ATTACK",command.actor_id,
            command.target_id,actor.group_id,engine.definition.encounter_id,
            engine.version,engine.profile.profile_id,self._facts(engine),
            (monster_bundle(snap,command.actor_id),),tuple(self._roles.items()),
            scene_narrative=self._scene(engine),action_narrative="Melee attack with selected weapon.",
            round_index=engine.round_index)
