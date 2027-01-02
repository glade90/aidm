"""DES-018.7 protected movement battle composition; the only source of playable battles (DES-018.7.4).

Always an explicit review, never an automatic upgrade of a B1 battle. The
stationary source fixture supplies reviewed monster roster/mechanics only; it
is a TEST_ONLY input here and is never returned as a playable battle.
No SQL access after the immutable BattleFixture is returned.
"""
from copy import deepcopy
from dataclasses import replace
import logging

from aidm.b1_live import _exact, _receipt
from aidm.catalogue import (CatalogueError, NotPlayable, MonsterCatalogue, read_character_base_ac, read_character_combat_facts,
    read_character_occupancy, read_monster_occupancy)
from aidm.catalogue_combat import prepare_reviewed_movement_battle
from aidm.combat.state import AbilityValue, ScenarioOverride, EquipmentRef
from aidm.combat.pequod_rules import _actor_class
from aidm.computed_geometry import ActorFootprint, ComputedScene, REVIEWED_PROVENANCE
from aidm.geometry import SpatialError, SpatialSnapshot, SpatialNode
from aidm.reviewed_movement import ReviewedActorMovement
from aidm.rule_profiles import RuleProfileRepository
from aidm.spatial_config import SpatialDataRequired, SpatialIssue, require_spatial_config

MOVEMENT_FIXTURE_ID="reviewed-movement-v1"
RALT_FIXTURE_ID="reviewed-s25-ralt-v1"
RALT_SOURCE_ID="S25"

# DES-001.7.1.2: the party of four in the other B1 battles. The only fact authored here is where Ralt stands: in open floor,
# clear of every approved start position. Everything else comes from approvals the private review already holds.
RALT_STARTS={"S12":(-5,21),"S15":(-7,24),"S16":(-6,7),"S20":(2,20)}
# The Project Owner, 2 January 2027: in each of the five battles Ralt begins with a random set of two spells. A test
# preparation: his review, his spell book in PEQUOD and the rule of one spell a day at his level stay as they are.
RALT_SPELLS_AT_RANDOM=2
RALT_FIXTURE_IDS=frozenset({RALT_FIXTURE_ID,*(f"reviewed-{s.lower()}-ralt-v1" for s in RALT_STARTS)})


def _read_once(reader):
    """One startup's approved rows, read once and shared by the battles that repeat them. Never kept afterwards."""
    rows={}
    def read(sql,params):
        key=(sql,tuple(params))
        if key not in rows:
            rows[key]=[dict(r) for r in reader(sql,params)]
        return [dict(r) for r in rows[key]]
    return read


def _verified_prepared_spells(reader,actor,entry):
    """Prepared spells named by the review, each present in the character's own active spellbook. No spell is cast."""
    from aidm.spell_catalogue import SpellCatalogue
    codes=entry["prepared_spells"]
    if not isinstance(codes,list) or len(set(map(str,codes)))!=len(codes):
        raise NotPlayable("Explicit prepared spell list required")
    book=SpellCatalogue(reader).spellbook(actor.display_name)
    if book.character.record_date!=entry["character_record_date"]:
        raise NotPlayable("Spellbook belongs to another character version")
    if set(codes)-{k.code for k in book.known_keys}:
        raise NotPlayable("Prepared spell is not in the character's spellbook")
    return tuple(codes)


def prepare_ralt_battle(reader,config,source_fixtures):
    """DES-001.3.2: S25 with Ralt as a fourth party member. Absent review: not offered. Present: complete or refused."""
    if "movement_review_ralt" not in config:
        return ()
    review=config["movement_review_ralt"]
    if not isinstance(review,dict) or review.get("source_id")!=RALT_SOURCE_ID or review.get("profile_revision")!="v1.3":
        raise NotPlayable("Exact S25 source and v1.3 movement profile required")
    from aidm.combat.fixtures import ralt_gaither
    built=_build(reader,config,source_fixtures,review,RALT_FIXTURE_ID,"movement_review_ralt",joining=(ralt_gaither(),))
    return (replace(built,display_label="B1 S25 with Ralt (party of four) 6 Goblins — movement",
                    spells_at_random=RALT_SPELLS_AT_RANDOM),)


def compose_ralt_review(config,source_id):
    """One approved scene joined by the one approved party of four; no new receipt and no private data in Git.

    From `movement_review_ralt`: all four characters, their test loadout, Ralt's prepared spells, the ammunition and
    the shot approval. From the battle's own movement review: scene, facts, bounds, every other start position and the
    scene approval. Both are already validated. Changing either approved entry changes this battle at the next start.
    """
    scene,party=config["movement_reviews"][source_id],config["movement_review_ralt"]
    return deepcopy({**scene,**{k:party[k] for k in ("actors","party_review_ref","missile","profile_revision")},
        "positions":{**scene["positions"],"ralt":{"xyz":[*RALT_STARTS[source_id],0],"orientation_degrees":0}}})


def prepare_ralt_scenarios(reader,config,source_fixtures):
    """DES-001.7.1.2: S12, S15, S16 and S20 with the approved party of four. Needs no entry of its own in the review.

    Offered only while the approved Ralt review is present. A battle whose approved scene leaves no legal place for him
    is left out and named in the technical log and by `b1_live check`; it never blocks the separately approved battles.
    """
    if "movement_review_ralt" not in config:
        return ()
    from aidm.combat.fixtures import ralt_gaither
    names={f.source_id:f.scenario_name for f in source_fixtures}
    result=[]
    for source_id in RALT_STARTS:
        ident=f"reviewed-{source_id.lower()}-ralt-v1"
        try:
            built=_build(reader,config,source_fixtures,compose_ralt_review(config,source_id),ident,
                         "ralt_scenarios."+source_id,joining=(ralt_gaither(),))
        except SpatialDataRequired as exc:
            logging.getLogger("aidm.technical").warning("RALT BATTLE NOT OFFERED %s: %s",ident,exc.issues[0].reason or exc)
            continue
        foes=names[source_id].removeprefix(f"B1 {source_id} — ")
        result.append(replace(built,display_label=f"B1 {source_id} with Ralt (party of four) {foes} — movement",
                              spells_at_random=RALT_SPELLS_AT_RANDOM))
    return tuple(result)


def _build(reader,config,source_fixtures,review,fixture_id,where,*,joining=()):
    """One battle, or a diagnostic that names it. A database outage is not a spatial fault and passes through."""
    try:
        return _prepare_movement(reader,config,source_fixtures,review,fixture_id,joining=joining)
    except (ValueError,TypeError,KeyError) as exc:
        # Only texts that are safe by contract: catalogue errors are public, geometry errors give their typed code.
        reason=(str(exc) if isinstance(exc,CatalogueError)
                else "geometry "+exc.code.value if isinstance(exc,SpatialError) else "")
        raise SpatialDataRequired((SpatialIssue("SPATIAL_REVIEW_REJECTED",where,reason),)) from exc


def prepare_reference_battle(reader,config,source_fixtures):
    """The separately reviewed reference battle; exact persisted facts, explicit review only."""
    if "movement_review" not in config:
        raise SpatialDataRequired((SpatialIssue("SPATIAL_REFERENCE_MISSING","movement_review"),))
    return _build(reader,config,source_fixtures,config["movement_review"],MOVEMENT_FIXTURE_ID,"movement_review")


def _prepare_movement(reader,config,source_fixtures,review,fixture_id,*,joining=()):
    if not isinstance(review,dict):
        raise NotPlayable("Explicit movement review object required")
    _exact(review,"source_id scene_review_ref party_review_ref scene facts actors positions lower upper missile"+
           (" profile_revision" if "profile_revision" in review else ""))
    scene_ref=_receipt(review["scene_review_ref"])
    party_ref=_receipt(review["party_review_ref"])
    matches=[f for f in source_fixtures if getattr(f,"source_id",None)==review["source_id"]]
    if len(matches)!=1 or matches[0].movement_snapshot is not None or matches[0].rules_snapshot is None:
        raise NotPlayable("Exact reviewed B1 source required")
    source=matches[0]
    original=source.definition
    if source.melee_plan is None:
        raise NotPlayable("Reviewed source mechanics required")
    roles=source.melee_plan.roles
    if joining:
        # The stored source keeps its accepted three characters; only this new definition has more.
        side=original.party.side
        joining=tuple(replace(a,side_id=side.side_id) for a in joining)
        ground=original.battleground
        spot=next(p.position for p in ground.initial_placements if p.actor_id==side.members[0].encounter_actor_id)
        from aidm.combat.state import ActorPlacement
        original=replace(original,party=replace(original.party,side=replace(side,members=(*side.members,*joining))),
            battleground=replace(ground,initial_placements=(*ground.initial_placements,
                *(ActorPlacement(a.encounter_actor_id,spot) for a in joining))))
        roles=(*roles,*((a.encounter_actor_id,dict(roles)[side.members[0].encounter_actor_id]) for a in joining))
    if not isinstance(review["scene"],str) or not review["scene"].strip():
        raise NotPlayable("Explicit reviewed open-space scene required")
    versions=config["combat_reference"]
    class_date=versions["class_level_record_date"]
    from aidm.reviewed_movement import require_movement_profile
    revision=review.get("profile_revision","v1.1")
    rules=RuleProfileRepository(reader).load("AIDM_BASIC_APPROVED",revision)
    profile=replace(source.profile,profile_id=require_movement_profile(rules),
        stationary_fixture=False,missile_enabled=review["missile"] is not None)
    party_ids={a.encounter_actor_id for a in original.party.members}
    all_ids={a.encounter_actor_id for a in original.members}
    if (not isinstance(review["actors"],dict) or set(review["actors"])!=party_ids
            or not isinstance(review["positions"],dict) or set(review["positions"])!=all_ids):
        raise NotPlayable("Complete explicit movement roster and positions required")
    qualifying=rules.require("RI-004","v1.0").selected_value["intervening_classes"]
    chars=[]
    inputs=[]
    party_bundles=[]
    from aidm.combat.modifiers import RuleBundle
    for actor in original.party.members:
        ident=actor.encounter_actor_id
        entry=review["actors"][ident]
        optional=" standing_orders commanding_pc_ref" if "standing_orders" in entry or "commanding_pc_ref" in entry else ""
        if actor.prepared_spells: optional+=" prepared_spells"
        _exact(entry,"character_record_date level_record_date appearance_record_date hp_current mock_encumbrance_cn mock_encumbrance_ref equipment overrides guidance"+optional)
        key=_actor_class(actor,class_date)
        facts=read_character_combat_facts(reader,actor.display_name,
            character_record_date=entry["character_record_date"],level=key.level,
            level_record_date=entry["level_record_date"],class_level_record_date=class_date)
        if facts.class_code!=key.character_class or type(entry["hp_current"]) is not int or not 1<=entry["hp_current"]<=facts.max_hp:
            raise NotPlayable("Reviewed current HP or attained class differs from source")
        occ=read_character_occupancy(reader,actor.display_name,"B1",record_date=entry["appearance_record_date"])
        d=occ.dimensions
        if not isinstance(entry["equipment"],list) or not entry["equipment"]:
            raise NotPlayable("Explicit reviewed movement loadout required")
        items=[]
        for item in entry["equipment"]:
            _exact(item,"item_ref label")
            items.append(EquipmentRef(_receipt(item["item_ref"]),item["label"],party_ref,"REVIEWED_TEST_LOADOUT"))
        if not isinstance(entry["overrides"],list):
            raise NotPlayable("Explicit scenario override list required")
        abilities=dict(facts.abilities)
        overrides=[]
        for override in entry["overrides"]:
            _exact(override,"ability value approval_ref")
            name=override["ability"]
            if name not in abilities or type(override["value"]) is not int or not 3<=override["value"]<=18:
                raise NotPlayable("Invalid reviewed ability override")
            overrides.append(ScenarioOverride(name,abilities[name],override["value"],_receipt(override["approval_ref"])))
        if len({o.field_name for o in overrides})!=len(overrides):
            raise NotPlayable("Duplicate reviewed override")
        updated=replace(actor,source_ref=facts.identity.source_ref,sex=facts.identity.sex,
            sex_source_ref=facts.identity.source_ref,hp_current=entry["hp_current"],hp_max=facts.max_hp,
            ability_scores=tuple(AbilityValue(k,v) for k,v in facts.abilities),scenario_overrides=tuple(overrides),
            equipped_items=tuple(items),attack_profiles=(items[0].item_ref,),armor_class_source=None,
            wielded_weapon_ref=None,standing_orders=entry.get("standing_orders",actor.standing_orders),
            commanding_pc_ref=entry.get("commanding_pc_ref",actor.commanding_pc_ref))
        if actor.unarmoured_base_ac is not None:
            updated=replace(updated,unarmoured_base_ac=read_character_base_ac(reader,actor.display_name,
                character_record_date=entry["character_record_date"]))
        if actor.prepared_spells:
            updated=replace(updated,prepared_spells=_verified_prepared_spells(reader,actor,entry))
        chars.append(updated)
        if not isinstance(entry["guidance"],str) or not entry["guidance"].strip():
            raise NotPlayable("Explicit reviewed movement party guidance required")
        party_bundles.append(RuleBundle("movement.party."+ident,party_ref,entry["guidance"],(ident,)))
        position=review["positions"][ident]
        _exact(position,"xyz orientation_degrees")
        inputs.append(ReviewedActorMovement(ActorFootprint(ident,d.source_ref,float(d.d1_ft),
            float(d.d2_ft),position["orientation_degrees"],float(d.height_ft),
            facts.race.upper() in qualifying),updated.source_ref,d.approval_ref,updated.origin,
            mock_encumbrance_cn=entry["mock_encumbrance_cn"],mock_encumbrance_ref=_receipt(entry["mock_encumbrance_ref"]),
            character_level_record_date=entry["level_record_date"]))
    catalogue=MonsterCatalogue(reader)
    for actor in original.members:
        if actor.encounter_actor_id in party_ids:
            continue
        parts=actor.source_ref.split(":")
        if len(parts)!=4 or parts[0]!="Rules.Monster":
            raise NotPlayable("Exact reviewed monster source required")
        _,rs,code,version=parts
        mon=catalogue.resolve(rs,code,record_date=version)
        occ=read_monster_occupancy(reader,rs,code,record_date=version)
        position=review["positions"][actor.encounter_actor_id]
        _exact(position,"xyz orientation_degrees")
        inputs.append(ReviewedActorMovement.from_monster(actor.encounter_actor_id,mon,
            occupancy_approval_ref=occ.dimensions.approval_ref,short_exception=occ.short_exception,
            orientation_degrees=position["orientation_degrees"]))
    # The mock roster supplies its own standing orders. Rebind source identities
    # when the trusted DB-backed character facts replace the fixture identities.
    source_map={old.source_ref:new.source_ref for old,new in zip(original.party.members,chars,strict=True)}
    chars=[replace(a,commanding_pc_ref=source_map.get(a.commanding_pc_ref,a.commanding_pc_ref))
           for a in chars]
    party=replace(original.party,side=replace(original.party.side,members=tuple(chars)))
    definition=replace(original,encounter_id=fixture_id,party=party,rules_profile_ref=profile.profile_id)
    ground=definition.battleground
    nodes=[]
    for actor in definition.members:
        position=review["positions"][actor.encounter_actor_id]["xyz"]
        if not isinstance(position,list) or len(position)!=3:
            raise NotPlayable("Exact local coordinates required")
        nodes.append(SpatialNode(actor.encounter_actor_id,"actor",ground.area.area_id,
            "reviewed-movement-local",*position))
    # Explicit object-free planar test room; no invented wall/cover facts.
    scene=ComputedScene(tuple(review["lower"]),tuple(review["upper"]),True,profile.profile_id,
        scene_ref,actors=tuple(x.footprint for x in inputs),contact_melee=True,
        open_space_no_cover=True,reviewed_scene_ref=scene_ref)
    graph=SpatialSnapshot(1,tuple(nodes),(),REVIEWED_PROVENANCE)
    definition=replace(definition,battleground=replace(ground,zone_relations=(),melee_relations=(),
        spatial_snapshot=graph,computed_scene=scene))
    # Keep reviewed combat-only source guidance and actor roles. New scene
    # receipt explicitly confirms original nonspatial facts still apply.
    if (not isinstance(review["facts"],dict) or set(review["facts"])!=set(dict(source.melee_plan.facts))
            or any(type(v) is not bool for v in review["facts"].values())):
        raise NotPlayable("Explicit reviewed nonspatial facts required")
    # These are approved environmental/source facts, not dynamic spatial
    # facts. Melee eligibility remains current graph authority in Combat.
    plan=replace(source.melee_plan,roles=roles,actor_sources=tuple((a.encounter_actor_id,a.source_ref)
        for a in definition.members),scene=review["scene"],facts=tuple(sorted(review["facts"].items())),
        bundles=tuple(party_bundles)+tuple(b for b in source.melee_plan.bundles if not party_ids.intersection(b.actor_ids)))
    missile=None
    if review["missile"] is not None:
        from aidm.combat.missile import MissileScene
        spec=review["missile"]
        _exact(spec,"ordinary_character_shot_review_ref ammunition")
        ref=_receipt(spec["ordinary_character_shot_review_ref"])
        if not isinstance(spec["ammunition"],list) or not spec["ammunition"]:
            raise NotPlayable("Explicit reviewed ordinary missile ammunition required")
        rows=[]
        for row in spec["ammunition"]:
            _exact(row,"actor_id weapon_ref count")
            if row["actor_id"] not in party_ids:
                raise NotPlayable("Monster missile modifiers not supported")
            rows.append((row["actor_id"],row["weapon_ref"],row["count"]))
        missile=MissileScene(tuple(rows),(),ref)
    return prepare_reviewed_movement_battle(reader,fixture_id=fixture_id,
        definition=definition,profile=profile,actors=tuple(inputs),scene_review_ref=scene_ref,
        party_review_ref=party_ref,record_date=versions["record_date"],
        class_level_record_date=class_date,chart_record_date=config["chart_version"],
        initial_game_seconds=source.initial_game_seconds,melee_plan=plan,reviewed_missile_scene=missile)


def prepare_playable_fixtures(reader, config, source_fixtures):
    """Compose the protected selector set atomically: five B1 battles plus the reference, all with movement.

    The party-of-four battles join them only when the approved Ralt review is present (DES-001.3.2, DES-001.7.1.2).

    There is no stationary alternative (DES-018.7.4). Missing or invalid
    spatial data raises SpatialDataRequired and no battle is returned.
    """
    require_spatial_config(config)
    from aidm.b1_bootstrap import ReviewedB1Battle
    from aidm.b1_fixtures import read_candidates
    candidates=read_candidates()
    expected={c.source_id:c.fixture_id for c in candidates}
    reviews=config["movement_reviews"]
    if (len(source_fixtures)!=len(expected)
            or any(not isinstance(f,ReviewedB1Battle) or f.source_id not in expected
                   or f.fixture_id!=expected[f.source_id]
                   or not f.profile.stationary_fixture or f.movement_snapshot is not None
                   for f in source_fixtures)
            or {f.source_id for f in source_fixtures}!=set(expected)):
        raise NotPlayable("Complete reviewed five-source set required")
    reference=prepare_reference_battle(reader,config,source_fixtures)
    result=[]
    for source in source_fixtures:
        ident=source.source_id
        # The existing generic builder deliberately rejects B1 IDs. Use its
        # fully validated output to replace only the trusted B1 snapshot,
        # preserving source approval provenance, selector ID and label.
        built=_build(reader,config,source_fixtures,reviews[ident],
                     "reviewed-movement-"+ident.lower(),"movement_reviews."+ident)
        result.append(replace(source,definition=replace(built.definition,encounter_id=source.fixture_id),
            dice=built.dice,profile=built.profile,hit_chart=built.hit_chart,
            melee_plan=built.melee_plan,rules_snapshot=built.rules_snapshot,
            movement_snapshot=built.movement_snapshot,reviewed_missile_scene=built.reviewed_missile_scene,
            scenario_name=source.scenario_name+" — movement"))
    once=_read_once(reader)
    return (*result,reference,*prepare_ralt_battle(once,config,source_fixtures),
            *prepare_ralt_scenarios(once,config,source_fixtures))
