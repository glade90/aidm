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
from aidm.combat.modifiers import ModifierDecision
from aidm.combat.test.test_movement import managed_order, movement_plan
from aidm.combat.test.test_party_plan import start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.config import load_config
from aidm.web.app import create_chat_app
from fastapi.testclient import TestClient


class OrdinaryModifierDouble:
    def interpret(self, ctx):
        return ModifierDecision(ctx, "NO_MODIFIER", "Offline ordinary attack oracle", (), contract="melee-v4")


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
    layouts=set()
    for c in read_candidates():
        r=proposal["movement_reviews"][c.source_id]
        assert r["source_id"]==c.source_id and r["profile_revision"]=="v1.3"
        assert r["scene_review_ref"] is r["party_review_ref"] is None
        assert r["actors"]==before["movement_review"]["actors"]
        assert set(r["positions"])==set(r["actors"]) | {a["actor_id"] for a in c.roster()}
        assert len({tuple(p["xyz"]) for p in r["positions"].values()})==3+c.count_max
        assert r["facts"]==before["reviews"][c.source_id]["facts"]
        party=[tuple(r["positions"][k]["xyz"]) for k in r["actors"]]
        foes=[tuple(r["positions"][a["actor_id"]]["xyz"]) for a in c.roster()]
        for side in (party,foes):
            x0,y0,_=side[0]
            x1,y1,_=side[1]
            assert any((x-x0)*(y1-y0)!=(y-y0)*(x1-x0) for x,y,_ in side[2:])
        layouts.add((tuple(sorted(party)),tuple(foes)))
    assert len(layouts)==5
    # Private JSON key order must not move a particular character.
    reordered=deepcopy(config)
    reordered["movement_review"]["actors"]=dict(reversed(list(config["movement_review"]["actors"].items())))
    assert draft_all_movement_reviews(reordered)["movement_reviews"]==proposal["movement_reviews"]
    with pytest.raises(NotPlayable): draft_all_movement_reviews(proposal)


def test_five_complete_real_admissions_and_isolated_engine_reset():
    query,base,config=inputs()
    cfg=approved(config)
    _,results=prepare_reviewed_battles(query,cfg)
    assert all(r.status=="READY" for r in results), [(r.source_id,r.blockers) for r in results]
    stationary=tuple(r.fixture for r in results)
    assert {s.status for s in stationary}=={"TEST_ONLY"}, "a source stage is never a playable battle"
    with pytest.raises(NotPlayable,match="SPATIAL_REVIEWS_MISSING"):
        prepare_playable_fixtures(query,config,stationary)
    playable=prepare_playable_fixtures(query,cfg,stationary)
    assert len(playable)==6
    assert playable[-1].fixture_id==MOVEMENT_FIXTURE_ID and {p.status for p in playable}=={"READY"}
    assert all(s.profile.stationary_fixture and s.movement_snapshot is None for s in stationary)
    base.closed=True
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:FixedRollSource((6,3,1)),
        battle_fixtures=playable,require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierDouble())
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


def test_all_five_playable_selectors_execute_round_and_reset():
    query,base,config=inputs()
    cfg=approved(config)
    _,results=prepare_reviewed_battles(query,cfg)
    fixtures=prepare_playable_fixtures(query,cfg,tuple(r.fixture for r in results))
    base.closed=True
    # All paths use actual managed combat, deterministic movement and clock;
    # only CB01/02 intentions and CB06 ordinary miss modifier are doubles.
    for i,c in enumerate(read_candidates()):
        f=next(f for f in fixtures if f.fixture_id==c.fixture_id)
        foes=f.definition.opposing_forces[0].side.members
        first,second=foes[:2]
        nodes={n.entity_id:n for n in f.definition.battleground.spatial_snapshot.nodes}
        a,b=nodes["alho"],nodes[first.encounter_actor_id]
        v,w=nodes["evro"],nodes[second.encounter_actor_id]
        # The first two opponents have unobstructed lanes in each layout;
        # other actors occupy the staggered and flanking positions.
        assert a.y_ft==b.y_ft and v.y_ft==w.y_ft
        humans=movement_plan(managed_order("alho",weapon="flail",target=first.encounter_actor_id,
                                            destination=(b.x_ft-5,b.y_ft,0)),managed_order("sho-rembo"))
        ally=movement_plan(managed_order("evro",agent=True))
        opposing=movement_plan(*(managed_order(a.encounter_actor_id,agent=True,
                      weapon=a.selected_weapon_ref if a==second else None,
                      target="evro" if a==second else None,
                      destination=(v.x_ft+5,v.y_ft,0) if a==second else None) for a in foes))
        transport=Transport([humans,ally,opposing])
        faces=((6,3),(3,6),(4,4))[i%3]
        source=FixedRollSource((*faces,*([1]*20)))
        service=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
            intent_policy=NarrationPolicy(),roll_source_factory=lambda:source,
            battle_fixtures=fixtures,require_authoritative_rules=True,
            fixture_modifier_policy=OrdinaryModifierDouble())
        app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                            logger=FakeLogger(),combat_session_handler=service)
        with TestClient(app) as client:
            view=start(client,f)
            e=service._sessions["s1"].engine
            before=e.spatial_provider.snapshot()
            reply=declare(client,view,"Controlled advance and attack.",ident="test-"+c.source_id)
            assert reply["combat"]["current_round"]==2, reply
            assert not e._blocked_reason
            moves=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED" and x.details["actual_feet"]>0]
            assert {x.actor_id for x in moves}=={"alho",second.encounter_actor_id}
            assert {x.actor_id for x in e.journal() if x.kind=="MELEE_RESOLVED"}=={"alho",second.encounter_actor_id}
            assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1
            assert source.cursor==4
            reset=client.post("/api/turn",json={"session_id":"s1",
                "combat":{"kind":"RESET","encounter_id":view["encounter_id"],"fixture_id":f.fixture_id}})
            assert reset.status_code==200
            fresh=service._sessions["s1"].engine
            assert fresh is not e and fresh.spatial_provider.snapshot()==before
            assert fresh.clock_runtime.player_clock()["completed_combat_rounds"]==0
