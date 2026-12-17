"""DES-018.7.3: full five-source protected admission using SQL doubles only."""
from copy import deepcopy
from decimal import Decimal
import pytest

from aidm.b1_fixtures import read_candidates
from aidm.b1_live import prepare_reviewed_battles, reviewed_reference_config
from aidm.catalogue import (CHARACTER_OCCUPANCY_SQL, MONSTER_OCCUPANCY_SQL,
    CHARACTER_COMBAT_FACT_SQL, CHARACTER_LEVEL_FACT_SQL, RULE_PROFILE_SQL,
    RULE_SELECTION_SQL, NotPlayable)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.movement_live import prepare_playable_fixtures, MOVEMENT_FIXTURE_ID
from aidm.movement_review_draft import draft_all_movement_reviews, draft_movement_review
from aidm.test.test_b1_live import setup
from aidm.test.test_pequod_combat_rules import Reader, CLASS_VERSION
from aidm.test.test_movement_occupancy import MovementProfileReader, character, monster
from aidm.combat.session import CombatSessionService
from aidm.combat.dice import FixedRollSource
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy
from aidm.computed_geometry import REVIEWED_PROVENANCE
from aidm.movement import MoveIntent


def inputs():
    old, config=setup()
    for row in old.monsters:
        row.update(D1Feet=Decimal("5"),D2Feet=Decimal("5"),ZFeet=Decimal("6"),
                   Alignment="Chaotic",GeneralDescription="Offline approved tactical source.")
    base=Reader(old)
    rules=MovementProfileReader(tactical_rule=True)
    actors={a.display_name:a for a in canonical_three_vs_three().encounter.party.members}
    def query(sql,params):
        assert not base.closed, "No SQL after preparation"
        if sql in (RULE_PROFILE_SQL,RULE_SELECTION_SQL) and params[-1]=="v1.3":
            return rules(sql,params)
        if sql==CHARACTER_OCCUPANCY_SQL:
            return [character(CharacterName=params[0],OccupiedZFeet=Decimal(
                "3" if params[0]=="Sho-Rembo" else "6"))]
        if sql==MONSTER_OCCUPANCY_SQL:
            return [monster(MonsterCode=params[1],RecordDate=params[2],ZFeet=Decimal("6"))]
        if sql==CHARACTER_COMBAT_FACT_SQL:
            a=actors[params[0]]
            abilities={v.name:v.source_value for v in a.ability_scores}
            return [dict(RecordDate=params[1],CharacterName=params[0],Active=1,
                Race="Halfling" if params[0]=="Sho-Rembo" else "Human",Sex="Female",
                **{field:abilities[key] for key,field in zip(
                    ("STR","INT","WIS","CON","DEX","CHA"),
                    ("Strength","Intelligence","Wisdom","Constitution","Dexterity","Charisma"))})]
        if sql==CHARACTER_LEVEL_FACT_SQL:
            a=actors[params[0]]
            return [dict(RecordDate=params[1],CharacterName=params[0],Level=params[2],Active=1,
                CharacterRecordDate="2026-10-18",ClassLevelRecordDate=CLASS_VERSION,
                RulesetCode="MentzerBECMI",Class="Halfling" if params[0]=="Sho-Rembo" else "Fighter",
                MaxHP=a.hp_max)]
        return base(sql,params)
    config=draft_movement_review(config)
    ref=config["movement_review"]
    ref.update(scene_review_ref="offline.reference.scene",party_review_ref="offline.reference.party",
               profile_revision="v1.3",scene="Offline reference arena")
    for a in ref["actors"].values():
        a["mock_encumbrance_ref"]="offline.mock.cn"
    config=reviewed_reference_config(config)
    return query,base,config


def approved(config):
    proposal=draft_all_movement_reviews(config)
    for ident,r in proposal["movement_reviews"].items():
        r.update(scene_review_ref="offline.scene."+ident,party_review_ref="offline.party."+ident)
    return proposal


def test_all_five_draft_is_explicit_and_never_approves_or_modifies_reference():
    _,_,config=inputs()
    before=deepcopy(config)
    proposal=draft_all_movement_reviews(config)
    assert config==before and all(proposal[k]==v for k,v in before.items())
    for c in read_candidates():
        r=proposal["movement_reviews"][c.source_id]
        assert r["source_id"]==c.source_id and r["profile_revision"]=="v1.3"
        assert r["scene_review_ref"] is r["party_review_ref"] is None
        assert r["actors"]==before["movement_review"]["actors"]
        assert set(r["positions"])==set(r["actors"]) | {a["actor_id"] for a in c.roster()}
        assert len({tuple(p["xyz"]) for p in r["positions"].values()})==3+c.count_max
        assert r["facts"]==before["reviews"][c.source_id]["facts"]
    with pytest.raises(NotPlayable): draft_all_movement_reviews(proposal)


def test_five_complete_real_admissions_and_isolated_engine_reset():
    query,base,config=inputs()
    cfg=approved(config)
    _,results=prepare_reviewed_battles(query,cfg)
    assert all(r.status=="READY" for r in results), [(r.source_id,r.blockers) for r in results]
    stationary=tuple(r.fixture for r in results)
    legacy=prepare_playable_fixtures(query,config,stationary)
    assert legacy[:5]==stationary and legacy[-1].fixture_id==MOVEMENT_FIXTURE_ID
    playable=prepare_playable_fixtures(query,cfg,stationary)
    assert len(playable)==6
    assert playable[-1]==legacy[-1]
    assert all(s.profile.stationary_fixture and s.movement_snapshot is None for s in stationary)
    base.closed=True
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:FixedRollSource((6,3,1)),
        battle_fixtures=playable,require_authoritative_rules=True,
        fixture_modifier_policy=object())
    for c in read_candidates():
        f=next(f for f in playable if f.fixture_id==c.fixture_id)
        orig=next(s for s in stationary if s.fixture_id==c.fixture_id)
        assert f.source_id==c.source_id and f.approval_refs==orig.approval_refs
        assert f.status=="READY" and not f.profile.stationary_fixture
        assert f.profile.profile_id.endswith(":v1.3")
        assert f.movement_snapshot.profile==f.rules_snapshot.profile
        assert len(f.movement_snapshot.profile.decisions)==14
        assert f.definition.opposing_forces[0].groups==orig.definition.opposing_forces[0].groups
        assert [(a.encounter_actor_id,a.hp_current,a.equipped_items) for a in f.definition.opposing_forces[0].side.members]==[
            (a.encounter_actor_id,a.hp_current,a.equipped_items) for a in orig.definition.opposing_forces[0].side.members]
        assert len(f.definition.members)==3+c.count_max
        assert f.definition.battleground.spatial_snapshot.provenance==REVIEWED_PROVENANCE
        e=svc._fresh_encounter("offline-"+c.source_id,f.fixture_id).engine
        fresh=svc._fresh_encounter("reset-"+c.source_id,f.fixture_id).engine
        assert e.spatial_provider is not fresh.spatial_provider
        assert e.spatial_provider.snapshot()==fresh.spatial_provider.snapshot()
        assert {g.feet for g in e.current_movement_grants()}=={20,30,40}
        assert e.definition.encounter_id!=fresh.definition.encounter_id
        assert len(e.current_movement_grants())==3+c.count_max


@pytest.mark.parametrize("fault",["missing","extra","source","profile","receipt","duplicate_scene","missing_reference","position","overlap","bounds"])
def test_invalid_multi_review_fails_closed(fault):
    query,_,config=inputs()
    cfg=approved(config)
    _,results=prepare_reviewed_battles(query,cfg)
    stationary=tuple(r.fixture for r in results)
    reviews=cfg["movement_reviews"]
    r=reviews["S12"]
    if fault=="missing": reviews.pop("S12")
    elif fault=="extra": reviews["S99"]=deepcopy(r)
    elif fault=="source": r["source_id"]="S15"
    elif fault=="profile": r["profile_revision"]="v1.2"
    elif fault=="receipt": r["scene_review_ref"]=None
    elif fault=="duplicate_scene": r["scene_review_ref"]=reviews["S15"]["scene_review_ref"]
    elif fault=="missing_reference": cfg.pop("movement_review")
    elif fault=="position": r["positions"].pop("alho")
    elif fault=="overlap": r["positions"]["alho"]=deepcopy(r["positions"]["evro"])
    elif fault=="bounds": r["positions"]["alho"]["xyz"]=[1000,0,0]
    with pytest.raises(ValueError): prepare_playable_fixtures(query,cfg,stationary)
