"""DES-001.7.9: offline catalogue-to-Combat prototype composition boundary.

The authoritative Encounter service (DES-020) will eventually own this step.
Here the trusted test/bootstrap layer combines an ALREADY RESOLVED, immutable
CombatRosterHandoff with an explicitly authored scene/party template. Neither
CombatEngine nor CombatSessionService opens or even receives a SQL connection.

Usage:
    handoff = build_test_handoff(scenario, catalogue, mechanics_verified_ref="...")
    encounter = prepare_prototype_encounter(handoff, authored_template=fixture.encounter,
                                            mechanics_supported=trusted_rules_checker)
    service = CombatSessionService(prototype_encounter=encounter)

Change Log: 2026-11-26 DAVOS — source-pinned offline Encounter→Combat test bootstrap.
"""
from __future__ import annotations

from dataclasses import replace
import json
from typing import Callable

from aidm.catalogue import CombatMonsterProfile, CombatRosterHandoff, NotPlayable
from aidm.combat.state import (
    CombatSide, EncounterDefinition, MonsterDefinitionSnapshot,
    OpposingForce, Origin,
)


def _fail(message: str) -> None:
    raise NotPlayable(message)


def prepare_prototype_encounter(
    handoff: CombatRosterHandoff,
    *,
    authored_template: EncounterDefinition,
    mechanics_supported: Callable[[CombatMonsterProfile], bool],
    modifiers_supported: Callable[[CombatMonsterProfile], bool] | None = None,
) -> EncounterDefinition:
    """Instantiate ONLY a trusted complete roster into a previously authored scene.

    This does not create geometry, grant source approval, interpret special
    attacks, determine surprise, roll HP, equip unspecified weapons or choose a
    party. The caller must have completed test-case, species and mechanics gates
    BEFORE passing the handoff. An explicit trusted rules capability check is
    mandatory even for a basic melee prototype.

    The existing stationary-mêlée CombatEngine is NOT a generic monster-rules
    interpreter; a false capability check must veto unsupported species or
    special abilities rather than silently treating them as ordinary attacks.
    """
    if not isinstance(handoff, CombatRosterHandoff):
        _fail("A trusted resolved combat roster is required")
    if not isinstance(authored_template, EncounterDefinition):
        _fail("An explicit authored encounter template is required")
    if not callable(mechanics_supported):
        _fail("A verified combat rules capability check is required")
    if not handoff.mechanics_verified_ref or not handoff.origin_reference:
        _fail("Source and mechanics approval references required")
    if len(authored_template.opposing_forces) != 1:
        _fail("Prototype supports one authored opposing force")
    if not handoff.actors or not handoff.sources:
        _fail("Empty monster roster")
    try:
        scenario_party = json.loads(handoff.party_roster_json)
        scene_facts = json.loads(handoff.scene_facts_json)
    except (ValueError, TypeError):
        _fail("Invalid resolved scene/party")
    if not isinstance(scenario_party, list) or not isinstance(scene_facts, dict):
        _fail("Invalid resolved scene/party")
    expected_party = {a.encounter_actor_id: a.hp_current
                      for a in authored_template.party.members}
    try:
        supplied_party = {p["actor_id"]: p["hp_start"] for p in scenario_party}
    except (KeyError, TypeError):
        _fail("Incomplete party roster")
    if (len(supplied_party) != len(scenario_party)
            or supplied_party != expected_party
            or any(type(h) is not int or h < 1 for h in supplied_party.values())):
        _fail("Party differs from the approved authored template")
    if scene_facts.get("approved_for_test_bootstrap") is not True:
        _fail("Authored scene not approved for test bootstrap")

    profiles = {p.identity: p for p in handoff.sources}
    if len(profiles) != len(handoff.sources):
        _fail("Duplicate catalogue version in combat handoff")
    for profile in profiles.values():
        if (len(profile.identity) != 3 or not all(profile.identity)
                or type(profile.armor_class) is not int
                or not profile.hit_dice_text or not profile.attack_pattern
                or not profile.damage_pattern or not profile.save_as
                or type(profile.morale) is not int):
            _fail("Incomplete pinned monster mechanics")
        # The current deterministic engine has no generic special-attack
        # executor. Even a mistaken/overbroad callback must not silently
        # treat poison, paralysis, leader bonuses or daylight penalties as
        # vanilla melee. Such sources require the separate rules build.
        if profile.special_attacks_features.strip():
            # Nonempty natural-language rules are NOT permission to quietly
            # run baseline melee. An independently approved capability must
            # explicitly attest this exact pinned Combat-guidance source.
            # No SQL/callouts/LLM are invoked by this loader.
            if modifiers_supported is None:
                _fail("Unimplemented monster special feature")
            try:
                approved_modifier_support = modifiers_supported(profile)
            except Exception:
                _fail("Monster modifiers capability approval unavailable")
            if approved_modifier_support is not True:
                _fail("Monster source modifiers not approved for combat")
        try:
            supported = mechanics_supported(profile)
        except Exception:
            _fail("Rules capability verification unavailable")
        if supported is not True:
            _fail("Required monster mechanics are not implemented")

    force = authored_template.opposing_forces[0]
    originals = {m.encounter_actor_id: m for m in force.side.members}
    incoming = {a.actor_id: a for a in handoff.actors}
    if len(incoming) != len(handoff.actors) or set(originals) != set(incoming):
        _fail("Authored monster identities do not match source instances")
    by_id = {}
    for actor_id, original in originals.items():
        seed = incoming[actor_id]
        if original.origin is not Origin.CREATURE or seed.starting_hp < 1:
            _fail("Invalid creature instance")
        if seed.role.lower() not in ("ordinary", "standard"):
            _fail("Monster role modifiers need a source-rules implementation")
        profile = profiles.get(seed.source_version)
        if profile is None or seed.species_code != profile.identity[1]:
            _fail("Creature version does not match source profile")
        # The source encounter must explicitly choose a weapon; never infer
        # an item from HD or DamagePattern, even if its rules mention weapons.
        if (not seed.equipment or not original.equipped_items
                or original.equipped_items[0].item_ref != seed.equipment):
            _fail("Authored creature weapon not verified")
        ref = "Rules.Monster:" + ":".join(profile.identity)
        by_id[actor_id] = replace(
            original,
            source_ref=ref,
            hp_current=seed.starting_hp,
            hp_max=seed.starting_hp,
            armor_class_source=profile.armor_class,
            monster_hd_ref=profile.hit_dice_text,
            save_profile_ref=profile.save_as,
            attack_profiles=(profile.attack_pattern,),
            movement_profile_ref=ref + ":movement",
        )

    # Every authored group must contain one versioned species. A mixed group
    # requires a separately designed/validated encounter, not arbitrary
    # constructor side effects or a new morale mechanic.
    groups = []
    for group in force.groups:
        group_sources = {by_id[actor_id].source_ref for actor_id in group.member_actor_ids}
        if len(group_sources) != 1:
            _fail("Mixed species/version within an authored monster group")
        ref = next(iter(group_sources))
        source = next(p for p in profiles.values()
                      if ref == "Rules.Monster:" + ":".join(p.identity))
        groups.append(replace(group, monster_definition_ref=ref, morale_rating=source.morale))

    definitions = tuple(
        MonsterDefinitionSnapshot(
            "Rules.Monster:" + ":".join(p.identity),
            p.armor_class,
            p.hit_dice_text,
            p.attack_pattern,
            p.damage_pattern,
            "Source version pinned; movement not interpreted",
            p.save_as,
            p.morale,
            provenance="Rules.Monster:" + ":".join(p.identity)
                       + ";mechanics:" + handoff.mechanics_verified_ref,
        )
        for p in profiles.values()
    )
    members = tuple(by_id[m.encounter_actor_id] for m in force.side.members)
    new_force = OpposingForce(
        force.force_id,
        CombatSide(force.side.side_id, force.side.label, members,
                   default_controller=force.side.default_controller),
        tuple(groups),
    )
    return replace(authored_template, opposing_forces=(new_force,),
                   monster_definitions=definitions)


def prepare_reviewed_movement_battle(reader, *, fixture_id, definition, profile,
                                     actors, scene_review_ref, party_review_ref,
                                     record_date, class_level_record_date,
                                     chart_record_date, initial_game_seconds,
                                     melee_plan=None, reviewed_missile_scene=None):
    """Build a separate, explicitly reviewed DB-backed movement test battle.

    Called only at trusted bootstrap AFTER the DES-018.7.1 occupancy readback
    adapter has resolved the exact character/monster rows. `definition` is
    an explicit reviewed encounter with positions, bounds, equipment, HP and
    abilities; never convert an existing stationary B1 fixture by guessing.
    The existing read-only catalogue and rules provider are the only readers.
    No reader or query closure crosses into the resulting BattleFixture.
    """
    from aidm.battle_registry import BattleFixture, prepare_dice
    from aidm.catalogue import MonsterCatalogue, read_monster_occupancy, read_character_occupancy
    from aidm.combat.pequod_rules import load_combat_rules_snapshot, _actor_class
    from aidm.computed_geometry import REVIEWED_PROVENANCE
    from aidm.reviewed_movement import ReviewedActorMovement, ReviewedMovementSnapshot
    from aidm.combat.rules_reference import RuleProfile

    if (not isinstance(definition,EncounterDefinition) or not isinstance(profile,RuleProfile)
            or profile.stationary_fixture or profile.magic_enabled
            or type(actors) is not tuple or any(not isinstance(a,ReviewedActorMovement) for a in actors)):
        _fail("Explicit reviewed movement encounter required")
    ground=definition.battleground
    if (ground.spatial_snapshot is None or ground.spatial_snapshot.provenance!=REVIEWED_PROVENANCE
            or ground.computed_scene is None or ground.computed_scene.reviewed_scene_ref!=scene_review_ref):
        _fail("No automatic movement promotion of existing authored fixtures")
    members={a.encounter_actor_id:a for a in definition.members}
    if set(members)!={a.footprint.actor_id for a in actors}:
        _fail("Reviewed movement roster missing or foreign")
    # Exact active monster catalogue read and identity comparison; no latest
    # lookup and no invented movement rate. Occupancy approval itself belongs
    # to the separately reviewed persisted input adapter.
    catalogue=MonsterCatalogue(reader)
    party_facts={}
    tactical_sources={}
    for row in actors:
        actor=members[row.footprint.actor_id]
        if actor.origin is not row.origin or actor.source_ref!=row.roster_source_ref:
            _fail("Reviewed movement source differs from encounter roster")
        if row.origin is Origin.CREATURE:
            parts=row.roster_source_ref.split(":")
            if len(parts)!=4 or parts[0]!="Rules.Monster":
                _fail("Exact monster version required")
            _,ruleset,code,version=parts
            source=catalogue.resolve(ruleset,code,record_date=version)
            occupied=read_monster_occupancy(reader,ruleset,code,record_date=version)
            if (occupied.dimensions.d1_ft,occupied.dimensions.d2_ft,occupied.dimensions.height_ft,
                    occupied.movement_round_ft)!=(source.d1_feet,source.d2_feet,source.z_feet,source.movement_round_feet):
                _fail("Monster occupancy differs from pinned source")
            current=ReviewedActorMovement.from_monster(actor.encounter_actor_id,source,
                occupancy_approval_ref=occupied.dimensions.approval_ref,
                short_exception=occupied.short_exception,
                orientation_degrees=row.footprint.orientation_degrees)
            if (current!=row or actor.armor_class_source!=source.armor_class
                    or actor.monster_hd_ref!=source.hit_dice_text
                    or actor.save_profile_ref!=source.save_as):
                _fail("Monster data changed or differs from exact approved source")
            # Read only the exact approved source for own-creature tactics.
            # No Encounter-only reaction, treasure or hidden opponent context.
            tactical_sources[actor.encounter_actor_id]=replace(actor,
                tactical_alignment=source.alignment or None,
                tactical_description=source.general_description or None,
                tactical_source_ref=actor.source_ref)
        elif row.origin is Origin.CHARACTER:
            from aidm.catalogue import read_character_combat_facts
            parts=actor.source_ref.split(":")
            if len(parts)!=3 or parts[:2]!=["characters.Character",actor.display_name]:
                _fail("Exact versioned character identity required")
            key=_actor_class(actor,class_level_record_date)
            facts=read_character_combat_facts(reader,actor.display_name,
                character_record_date=parts[2],level=key.level,
                level_record_date=row.character_level_record_date,
                class_level_record_date=class_level_record_date)
            identity=facts.identity
            appearance=row.footprint.source_ref.split(":")
            if len(appearance)!=4 or appearance[:2]!=["characters.CharacterAppearance",actor.display_name]:
                _fail("Exact character appearance source required")
            occupied=read_character_occupancy(reader,actor.display_name,appearance[2],record_date=appearance[3])
            dims=occupied.dimensions
            if ((row.footprint.d1_ft,row.footprint.d2_ft,row.footprint.height_ft)
                    !=(float(dims.d1_ft),float(dims.d2_ft),float(dims.height_ft))
                    or row.occupancy_approval_ref!=dims.approval_ref or row.footprint.source_ref!=dims.source_ref):
                _fail("Character occupancy differs from persisted approved appearance")
            source_abilities=dict(facts.abilities)
            if (actor.source_ref!=identity.source_ref
                    or actor.sex_source_ref!=identity.source_ref or actor.sex!=identity.sex
                    or actor.hp_max!=facts.max_hp or key.character_class!=facts.class_code
                    or {a.name:a.source_value for a in actor.ability_scores}!=source_abilities
                    or actor.armor_class_source is not None
                    or any(o.field_name not in source_abilities
                           or o.source_value!=source_abilities[o.field_name]
                           or not 3<=o.scenario_value<=18 for o in actor.scenario_overrides)):
                _fail("Reviewed character state differs from exact active source")
            if actor.unarmoured_base_ac is not None:
                from aidm.catalogue import read_character_base_ac
                if read_character_base_ac(reader,actor.display_name,character_record_date=parts[2])!=actor.unarmoured_base_ac:
                    _fail("Unarmoured base AC differs from exact active source")
            if not actor.equipped_items or any(i.verification!="REVIEWED_TEST_LOADOUT"
                                              or i.source_ref!=party_review_ref
                                              for i in actor.equipped_items):
                _fail("Explicit reviewed party loadout required")
            party_facts[actor.encounter_actor_id]=facts
    if tactical_sources:
        forces=tuple(replace(f,side=replace(f.side,members=tuple(
            tactical_sources.get(a.encounter_actor_id,a) for a in f.side.members)))
            for f in definition.opposing_forces)
        definition=replace(definition,opposing_forces=forces)
    rules=load_combat_rules_snapshot(reader,record_date=record_date,
        class_level_record_date=class_level_record_date,chart_record_date=chart_record_date,
        profile_code="AIDM_BASIC_APPROVED",profile_revision=profile.profile_id.rsplit(":",1)[-1],actors=definition.members)
    movement=ReviewedMovementSnapshot(rules.profile,scene_review_ref,party_review_ref,actors)
    qualifying=rules.profile.require("RI-004","v1.0").selected_value["intervening_classes"]
    for row in actors:
        facts=party_facts.get(row.footprint.actor_id)
        if facts is not None and row.footprint.short_exception!=(facts.race.upper() in qualifying):
            _fail("Reviewed short stature exception disagrees with source race/rule")
    movement.validate(definition,profile,rules)
    dice=prepare_dice(definition,profile,require_all_ac=True,
                      hit_chart=rules.hit_chart,rules_snapshot=rules)
    return BattleFixture(fixture_id,definition,dice,profile,
        initial_game_seconds=initial_game_seconds,hit_chart=rules.hit_chart,
        rules_snapshot=rules,melee_plan=melee_plan,movement_snapshot=movement,
        reviewed_missile_scene=reviewed_missile_scene)
