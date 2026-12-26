"""Five distinct B1 roster regressions through the actual local launcher seam.

All source approvals and model responses here are deliberately MOCKS.
"""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from aidm.b1_live import inspect_catalogue, prepare_reviewed_battles
from aidm.catalogue import CHARACTER_IDENTITY_SQL, MONSTER_HIT_CHART_SQL, NotPlayable
from aidm.combat.dice import FixedRollSource
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.rules_reference import PrototypeReferenceProvider
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger, act
from aidm.config import load_config
from aidm.test.test_b1_bootstrap import CANDIDATES, RECORD, reviewed_melee
from aidm.test.test_battle_registry import turn
from aidm.test.test_catalogue import FakeQuery
from aidm.test.test_monster_hit_chart import approved_rows
from aidm.web.app import create_chat_app


class Reader(FakeQuery):
    disconnected=False
    identity_rows=()
    def __call__(self,sql,params):
        assert not self.disconnected, "Database accessed after fixture bootstrap"
        if sql==CHARACTER_IDENTITY_SQL:
            self.calls.append((sql,params))
            return [r for r in self.identity_rows if r['CharacterName']==params[0]]
        if sql==MONSTER_HIT_CHART_SQL:
            self.calls.append((sql,params))
            return approved_rows()
        return super().__call__(sql,params)


def equipment(item,label):
    return {"item_ref":item,"label":label}


def setup():
    # Owner-approved HR-002 flail; the remaining review receipts are MOCKS.
    party={"review_ref":"mock.party.review","house_rule_overlays":["HR-WEAPON-FLAIL-001"],"actors":{}}
    for ident,weapon,ac,sides,extra in (
        ("alho",equipment("flail","Flail"),3,8,[]),
        ("evro",equipment("longsword","Longsword"),2,8,[equipment("ordinary-shield","Shield")]),
        ("sho-rembo",equipment("handaxe","Handaxe"),1,6,[equipment("plus-one-shield","+1 shield")])):
        party["actors"][ident]={"equipment":[weapon,equipment("plate","Plate mail"),*extra],
            "expected_ac":ac,"weapon_damage_sides":sides,"role":"party character",
            "guidance":"Mock reviewed no extra modifiers."}
    config={"chart_version":"2026-11-29","party":party,"reviews":{}}
    species,scenarios,cases={},[],[]
    for c in CANDIDATES:
        row,children,source,rev=reviewed_melee(c)
        # Representative descriptive text for each distinct source type;
        # this is a mock, NOT a substitute for the live approved source.
        if c.source_id=="S15":
            source.update(SaveAs="Fighter 1",SpecialAttacksFeatures="One ordinary equipped weapon attack; no daylight penalty.")
        if c.source_id=="S20":
            source.update(SaveAs="Thief 1",SpecialAttacksFeatures="One equipped weapon attack; save as Thief 1 does not grant class skills.")
        species[c.species]=source
        scenarios.append(row)
        cases.extend(children)
        m=rev.melee
        config["reviews"][c.source_id]={
            "revision":rev.revision,"record_date":RECORD,"source_review_ref":rev.source_review_ref,
            "owner_scene_ref":rev.owner_scene_ref,"mechanics_ref":rev.mechanics_ref,
            "melee_review_ref":m.review_ref,
            "source_text":{"attack_pattern":source["AttackPattern"],"damage_pattern":source["DamagePattern"],
                "save_as":source["SaveAs"],"guidance":source["SpecialAttacksFeatures"]},
            "scene":m.scene,"facts":dict(m.facts),
            "weapons":{a["actor_id"]:equipment("shortsword","Short sword") for a in c.roster()}}
    return Reader(monsters=list(species.values()),scenarios=scenarios,cases=cases),config


def test_inspection_does_not_approve_and_preserves_distinct_ids():
    reader,config=setup()
    reader.monsters[0].update(SourceStatus="SourceChecked",Active=0)
    reader.scenarios[0].update(ScenarioStatus="Specified",ReadyForExecution=0)
    report=inspect_catalogue(reader,config["chart_version"])
    assert report["inspection_only"] and report["chart"]["approved_cells"]==224
    assert [r["source_id"] for r in report["entries"]]==[c.source_id for c in CANDIDATES]
    a=report["entries"][0]
    assert a["approved_version"] is None and a["draft_version"]==RECORD
    assert not a["scenario"]["ready"]
    assert reader.monsters[0]["Active"]==0


@pytest.mark.parametrize("fault",["receipt","text","weapon","version","scene","approval","missing"])
def test_invalid_entry_does_not_enable_or_block_other_four(fault):
    reader,config=setup()
    e=config["reviews"]["S12"]
    if fault=="receipt": e["source_review_ref"]=None
    elif fault=="text": e["source_text"]["guidance"]+=" changed"
    elif fault=="weapon": e["weapons"].pop(next(iter(e["weapons"])))
    elif fault=="version": e["record_date"]="2026-11-28"
    elif fault=="scene": e["scene"]="unreviewed daylight"
    elif fault=="approval": reader.monsters[0].update(SourceStatus="SourceChecked",Active=0)
    else: del config["reviews"]["S12"]
    _,results=prepare_reviewed_battles(reader,config)
    assert results[0].fixture is None and results[0].blockers
    assert all(r.status=="READY" for r in results[1:])


@pytest.mark.parametrize("fault",["ac","damage","no_receipt","missing_armour","missing_guidance"])
def test_party_review_fails_closed(fault):
    reader,config=setup()
    a=config["party"]["actors"]["alho"]
    if fault=="ac": a["expected_ac"]=6
    elif fault=="damage": a["weapon_damage_sides"]=6
    elif fault=="no_receipt": config["party"]["review_ref"]=None
    elif fault=="missing_armour": a["equipment"].pop()
    else: a["guidance"]=""
    with pytest.raises(ValueError):
        prepare_reviewed_battles(reader,config)


@pytest.mark.parametrize("candidate",CANDIDATES,ids=lambda c:c.source_id)
def test_each_source_fixture_start_real_round_and_reset(candidate):
    reader,config=setup()
    chart,results=prepare_reviewed_battles(reader,config)
    assert len(results)==5 and all(r.status=="READY" for r in results)
    fixtures=tuple(r.fixture for r in results)
    fixture=next(f for f in fixtures if f.source_id==candidate.source_id)
    foes=fixture.definition.opposing_forces[0].side.members
    assert [a.encounter_actor_id for a in foes]==[r["actor_id"] for r in candidate.roster()]
    assert [a.hp_current for a in foes]==list(candidate.source_hp)
    assert all(a.monster_hd_ref==candidate.hit_dice and a.armor_class_source==candidate.armor_class for a in foes)
    assert fixture.definition.opposing_forces[0].groups[0].morale_rating==candidate.morale
    assert PrototypeReferenceProvider(chart).effective_ac(fixture.definition.party.members[0],fixture.profile)[0]==3
    assert fixture.melee_plan is not None and fixture.hit_chart is chart
    graph = fixture.definition.battleground.spatial_provider().snapshot()
    actor_ids = {a.encounter_actor_id for a in fixture.definition.members}
    assert {n.entity_id for n in graph.nodes} == actor_ids
    assert len(graph.edges) == len(actor_ids) * (len(actor_ids) - 1) // 2
    opposing_pairs = {frozenset((a.encounter_actor_id, b.encounter_actor_id))
                      for a in fixture.definition.party.members for b in foes}
    assert {frozenset((e.entity_a, e.entity_b)) for e in graph.edges
            if e.melee_eligible} == opposing_pairs
    seen=[]
    def transport(body,key,timeout):
        ctx=json.loads(json.loads(body)["input"])
        seen.append(ctx)
        rule=ctx["authoritative_rules"][0]
        damage=[{"amount":1,"source_id":rule["source_id"],"reason":"Mock damage bonus","duration":"ACTION"}] if "+1 to weapon DAMAGE" in rule["rules"] else []
        response={"status":"OK","reason":"","hit_modifiers":[],"damage_modifiers":damage}
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(response)}]}]}
    model=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="fake",model="fixture",transport=transport),max_attempts=1)
    reader.disconnected=True
    faces=(6,2,*([1]*(candidate.count_max+2)),6,2,*([1]*40))
    service=CombatSessionService(battle_fixtures=fixtures,fixture_modifier_policy=model,
                                roll_source_factory=lambda:FixedRollSource(faces))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        html=client.get("/chat").text
        assert all(f'value="{c.fixture_id}">B1 {c.source_id} — {c.count_max} {c.label} — TEST_ONLY</option>' in html
                   for c in CANDIDATES)
        assert 'value="b1.stock.01" disabled' in html
        start=turn(client,fixture.fixture_id)["combat"]
        assert start["fixture_status"]=="TEST_ONLY"
        assert len(start["next_decision"]["allowed_targets"])==candidate.count_max
        after=act(client,start,foes[0].display_name,action_id="first")
        assert after["status"]=="NEEDS_PLAYER_INPUT"
        last=act(client,after["combat"],"HOLD",action_id="second")
        assert last["status"]=="NEEDS_PLAYER_INPUT"
        engine=service._sessions["s1"].engine
        assert engine.spatial_provider.snapshot() == graph
        assert last["combat"]["current_round"]==2
        assert any(e.kind=="ROUND_COMPLETED" for e in engine.journal())
        attacks=[e for e in engine.journal() if e.kind=="MELEE_RESOLVED" and e.actor_id in {a.encounter_actor_id for a in foes}]
        assert len(attacks)==candidate.count_max
        assert all(e.details["hit_table_rule_ref"]==chart.lookup(candidate.hit_dice,3)[1] for e in attacks)
        assert all(e.details["modifier_interpretation"]["contract"]=="melee-v4" for e in attacks)
        assert len(seen)>=candidate.count_max
        reset=turn(client,fixture.fixture_id,old=start["encounter_id"])["combat"]
        assert reset["encounter_id"]!=start["encounter_id"]
        reset_engine = service._sessions["s1"].engine
        assert reset_engine.spatial_provider is not engine.spatial_provider
        assert reset_engine.spatial_provider.snapshot() == graph
        assert all(service._sessions["s1"].engine.snapshot()["hp"][a.encounter_actor_id]==a.hp_current for a in foes)
        assert act(client,start,"HOLD",action_id="stale")["status"]=="BLOCKED"
        assert turn(client,"b1.stock.01",old=reset["encounter_id"])["status"]=="BLOCKED"


def test_same_species_distinct_source_entries_and_reviewed_versions():
    reader,config=setup()
    _,results=prepare_reviewed_battles(reader,config)
    left,right=(next(r.fixture for r in results if r.source_id==ident) for ident in ("S16","S25"))
    assert left.definition.opposing_forces[0].side.members[0].source_ref==right.definition.opposing_forces[0].side.members[0].source_ref
    assert {a.encounter_actor_id for a in left.definition.opposing_forces[0].side.members}.isdisjoint(
           a.encounter_actor_id for a in right.definition.opposing_forces[0].side.members)
    assert len(left.definition.opposing_forces[0].side.members)==8
    assert len(right.definition.opposing_forces[0].side.members)==6
