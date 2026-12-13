"""DES-018.7 reviewed movement runtime contract tests.

Reader fixtures are offline doubles; DES-018.7.1 exact persisted profile and
appearance data are an independent prerequisite to positive integrated UAT.
"""
from dataclasses import replace, FrozenInstanceError
from decimal import Decimal
import pytest

from aidm.catalogue import MonsterCatalogue, NotPlayable
from aidm.catalogue_combat import prepare_reviewed_movement_battle
from aidm.computed_geometry import ActorFootprint, ComputedSpatialProvider, REVIEWED_PROVENANCE, PROVENANCE
from aidm.geometry import SpatialError
from aidm.movement import MovementAllowance, MoveIntent
from aidm.reviewed_movement import ReviewedActorMovement, ReviewedMovementSnapshot, require_movement_profile
from aidm.combat.state import Origin
from aidm.combat.fixtures import canonical_movement_scene
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.engine import CombatEngine, CombatError, SurpriseResult, SurpriseKind, canonical_dice_kit
from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.battle_registry import BattleFixture
from aidm.combat.test.test_computed_geometry import make, node, actor, PROFILE
from aidm.combat.test.test_movement import ri003
from aidm.test.test_rule_profiles import loaded
from aidm.test.test_catalogue import monster_row, FakeQuery

def monster(**overrides):
    data=monster_row(code="ORC", **overrides)
    return MonsterCatalogue(FakeQuery(monsters=[data])).resolve(
        "MentzerBECMI","ORC",record_date=data["RecordDate"])

def verified_creature(source=None):
    return ReviewedActorMovement.from_monster("b",source if source is not None else monster(),
        occupancy_approval_ref="test.approved.occupancy",short_exception=False,orientation_degrees=0)

def reviewed_character(**kwargs):
    fields=dict(footprint=ActorFootprint("a","characters.CharacterAppearance:Alice:2026-12-13",
        5,5,0,height_ft=5.5,short_exception=False),
        roster_source_ref="characters.Character:Alice:2026-10-18",
        occupancy_approval_ref="test.approved.occupancy",origin=Origin.CHARACTER,
        mock_encumbrance_cn=800,mock_encumbrance_ref="test.approved.mock.cn",
        character_level_record_date="2026-10-18")
    fields.update(kwargs)
    return ReviewedActorMovement(**fields)

def test_monster_rate_and_dimensions_come_from_exact_version():
    source=monster(MovementRoundFeet=Decimal("27.5"),D1Feet=Decimal("6"),D2Feet=Decimal("4"))
    row=verified_creature(source)
    assert row.roster_source_ref=="Rules.Monster:MentzerBECMI:ORC:2026-11-21"
    assert row.footprint.d1_ft==6 and row.footprint.d2_ft==4
    assert row.footprint.height_ft==5
    grant=row.grant(3,7,ri003(),PROFILE)
    assert grant.feet==27.5 and grant.state_version==7 and grant.round_index==3
    assert grant.source_ref==row.roster_source_ref
    with pytest.raises(FrozenInstanceError): row.monster_round_feet=40

@pytest.mark.parametrize("changes",[
    {"active":False},{"source_status":"Draft"},{"movement_round_feet":None},
    {"d1_feet":None},{"z_feet":None},{"ruleset_code":"Other"},
])
def test_monster_missing_or_unapproved_data_rejected(changes):
    with pytest.raises(NotPlayable): verified_creature(replace(monster(),**changes))

def test_character_mock_encumbrance_uses_persisted_ri003_and_is_labelled():
    row=reviewed_character()
    g=row.grant(2,9,ri003(),PROFILE)
    assert g.feet==30 and g.state_version==9 and g.round_index==2
    assert g.source_ref=="RI-003@v1.0;MOCK_CN:test.approved.mock.cn"

@pytest.mark.parametrize("changes",[
    {"mock_encumbrance_cn":None},{"mock_encumbrance_cn":True},{"mock_encumbrance_cn":-1},
    {"mock_encumbrance_ref":None},{"occupancy_approval_ref":""},{"monster_round_feet":30},
    {"character_level_record_date":None},
    {"roster_source_ref":""},{"origin":Origin.NPC},
    {"footprint":ActorFootprint("a","test",5,5,0)},
])
def test_character_or_unknown_origin_missing_authority_rejected(changes):
    with pytest.raises(NotPlayable): reviewed_character(**changes)

def test_old_profile_cannot_activate_reviewed_movement():
    old=loaded()
    with pytest.raises(NotPlayable): require_movement_profile(old)
    with pytest.raises(NotPlayable): require_movement_profile(replace(old,revision="v1.1"))
    with pytest.raises(NotPlayable):
        ReviewedMovementSnapshot(old,"scene.review","party.review",(reviewed_character(),))

def reviewed_graph():
    _,s,scene=make((node("a",0),node("b",10)),actors=(actor("a"),actor("b")))
    scene=replace(scene,reviewed_scene_ref="scene.approved",contact_melee=True,open_space_no_cover=True)
    return replace(s,provenance=REVIEWED_PROVENANCE),scene

def test_reviewed_geometry_keeps_provenance_and_requires_state_versioned_grant():
    s,scene=reviewed_graph()
    g=ComputedSpatialProvider(s,scene)
    f=g.get_facts("a","b")
    assert f.provenance==REVIEWED_PROVENANCE and f.cover_source_ref=="scene.approved"
    move=MoveIntent("a",(10,0,0))
    grant=MovementAllowance("a",1,40,"test.approved",PROFILE)
    with pytest.raises(SpatialError):
        g.preview_move(move,(grant,),expected_version=1,round_index=1)
    with pytest.raises(SpatialError):
        g.move_batch((move,),(grant,),expected_version=1,round_index=1)
    assert g.snapshot() is s
    grant=replace(grant,state_version=3)
    assert g.preview_move(move,(grant,),expected_version=1,round_index=1).actual_feet==8
    receipt,=g.move_batch((move,),(grant,),expected_version=1,round_index=1)
    assert receipt.actual_feet==8 and g.get_facts("a","b").melee_eligible
    assert g.snapshot().provenance==REVIEWED_PROVENANCE
    assert g.get_facts("a","b").cover_source_ref=="scene.approved"
    assert g.get_facts("a","b").graph_snapshot_version==2

@pytest.mark.parametrize("kind",["synthetic_receipt","missing_receipt","missing_actor","unknown_stature"])
def test_reviewed_provenance_requires_complete_explicit_scene(kind):
    s,scene=reviewed_graph()
    if kind=="synthetic_receipt": s=replace(s,provenance=PROVENANCE)
    elif kind=="missing_receipt": scene=replace(scene,reviewed_scene_ref=None)
    elif kind=="missing_actor": scene=replace(scene,actors=scene.actors[:1])
    else: scene=replace(scene,actors=(replace(scene.actors[0],short_exception=None),scene.actors[1]))
    with pytest.raises(SpatialError): ComputedSpatialProvider(s,scene)

def test_reviewed_occupancy_and_scene_cannot_be_replaced_by_runtime():
    s,scene=reviewed_graph()
    g=ComputedSpatialProvider(s,scene)
    successor=replace(s,graph_snapshot_version=2)
    for candidate in (replace(scene,actors=(replace(scene.actors[0],d1_ft=5),scene.actors[1])),
                      replace(scene,reviewed_scene_ref="other"),
                      replace(scene,open_space_no_cover=False),
                      replace(scene,upper=(400,400,400))):
        with pytest.raises(SpatialError):
            g.replace_scene(successor,candidate,expected_version=1)
        assert g.snapshot() is s

def test_synthetic_adapter_cannot_activate_a_reviewed_graph():
    base=canonical_movement_scene().encounter
    bg=base.battleground
    bg=replace(bg,spatial_snapshot=replace(bg.spatial_snapshot,provenance=REVIEWED_PROVENANCE),
        computed_scene=replace(bg.computed_scene,reviewed_scene_ref="approved.test.scene"))
    definition=replace(base,battleground=bg)
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,stationary_fixture=False)
    dice=canonical_dice_kit(definition)
    with pytest.raises(NotPlayable):
        BattleFixture("reviewed-missing-authority",definition,dice,profile)
    source=FixedRollSource(())
    with pytest.raises(CombatError,match="reviewed movement authority"):
        CombatEngine(definition,surprise=SurpriseResult(SurpriseKind.NONE,definition.encounter_id,
          "ENCOUNTER_AGENT","test",profile.profile_id),roller=DiceRoller(source),dice=dice,
          profile=profile,session_id="test",managed_rounds=True,movement_allowances=lambda _:())
    assert source.cursor==0

def test_bootstrap_will_not_promote_stationary_or_synthetic_scene():
    base=canonical_movement_scene().encounter
    calls=[]
    def reader(*args):
        calls.append(args)
        raise AssertionError("must fail before SQL")
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,stationary_fixture=False)
    with pytest.raises(NotPlayable,match="No automatic movement promotion"):
        prepare_reviewed_movement_battle(reader,fixture_id="movement",definition=base,
            profile=profile,actors=(),scene_review_ref="scene",party_review_ref="party",
            record_date="2026-12-12",class_level_record_date="2026-10-18",
            chart_record_date="2026-11-29",initial_game_seconds=4500)
    assert calls==[]


from aidm.catalogue import (read_character_combat_facts, CHARACTER_COMBAT_FACT_SQL, CHARACTER_LEVEL_FACT_SQL,
                            CatalogueError)

def character_reader(*, change=None, missing=False):
    calls=[]
    row={"RecordDate":"2026-10-18","CharacterName":"Alice","Active":1,"Race":"Halfling",
        "Sex":"Female","Strength":10,"Intelligence":11,"Wisdom":12,"Constitution":13,
        "Dexterity":14,"Charisma":15}
    level={"RecordDate":"2026-10-19","CharacterName":"Alice","Level":1,"Active":1,
        "CharacterRecordDate":"2026-10-18","ClassLevelRecordDate":"2026-10-18",
        "RulesetCode":"MentzerBECMI","Class":"Halfling","MaxHP":6}
    def reader(sql,params):
        calls.append((sql,params))
        if sql==CHARACTER_COMBAT_FACT_SQL:
            assert params==("Alice","2026-10-18")
            data=dict(row)
        elif sql==CHARACTER_LEVEL_FACT_SQL:
            assert params==("Alice","2026-10-19",1)
            data=dict(level)
        else:
            raise AssertionError("Unexpected query")
        if missing: return []
        if change:
            data.update({k:v for k,v in change.items() if k in data})
        return [data]
    return reader,calls

def load_character(reader):
    return read_character_combat_facts(reader,"Alice",character_record_date="2026-10-18",
        level=1,level_record_date="2026-10-19",class_level_record_date="2026-10-18")

def test_character_facts_use_exact_versioned_ability_and_level_rows():
    reader,calls=character_reader()
    facts=load_character(reader)
    assert facts.identity.source_ref=="characters.Character:Alice:2026-10-18"
    assert facts.identity.sex.value=="Female" and facts.race=="Halfling"
    assert dict(facts.abilities)==dict(STR=10,INT=11,WIS=12,CON=13,DEX=14,CHA=15)
    assert facts.max_hp==6 and facts.class_code=="Halfling" and facts.level==1
    assert facts.level_source_ref=="characters.CharacterLevel:Alice:1:2026-10-19"
    assert len(calls)==2

@pytest.mark.parametrize("change",[
    {"CharacterRecordDate":"2026-10-17"},{"ClassLevelRecordDate":"2026-10-17"},
    {"Active":0},{"Level":2},{"CharacterName":"Bob"},{"MaxHP":0},
    {"Strength":19},{"Dexterity":True},{"Sex":False},{"RulesetCode":"Other"},
])
def test_missing_or_foreign_character_combat_facts_fail_closed(change):
    reader,_=character_reader(change=change)
    with pytest.raises(CatalogueError): load_character(reader)

def test_missing_character_combat_facts_do_not_invent_party():
    reader,_=character_reader(missing=True)
    with pytest.raises(CatalogueError): load_character(reader)
