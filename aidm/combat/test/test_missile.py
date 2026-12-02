"""DES-001.3.1 deterministic actual engine, scheduler, and HTTP regressions."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import CombatCommand, CombatEngine, CombatError, SurpriseKind, SurpriseResult
from aidm.combat.initiative import AttackIntent
from aidm.combat.missile import CoverFact, MissileScene, range_band, missile_intent, shot_facts
from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context, test_intentions as plans
from aidm.combat.rules_reference import PrototypeReferenceProvider, UnsupportedRule
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger, act
from aidm.config import load_config
from aidm.web.app import create_chat_app
from aidm.geometry import SpatialEdge


def make(faces=(6,2,13,4), *, extended=False, edit=lambda f,s:(f,s), plan=None):
    f, scene = edit(*missile_test_battle(extended=extended))
    source=FixedRollSource(faces)
    e=CombatEngine(f.definition,surprise=SurpriseResult(SurpriseKind.NONE,
        f.definition.encounter_id,"ENCOUNTER_AGENT","test.surprise",f.profile.profile_id),
        roller=DiceRoller(source),dice=f.dice,profile=f.profile,session_id="missile-test",
        missile_scene=scene,round_intentions=plan or (lambda rnd:plans(f.definition,f.profile,rnd)))
    return e,source


def cmd(e, decision, target=None, *, kind=None, ident=None):
    return CombatCommand(ident or f"a-{decision.round_index}-{decision.actor_id}",e.session_id,
        decision.actor_id,decision.version,decision.token,kind or e.declared_action(decision.actor_id),target)


def journal(e, kind):
    return [x for x in e.journal() if x.kind==kind]


@pytest.mark.parametrize("weapon,distance,expected", [
    ("shortbow",5,("SHORT",1)),("shortbow",50,("SHORT",1)),("shortbow",50.1,("MEDIUM",0)),
    ("shortbow",100,("MEDIUM",0)),("shortbow",100.1,("LONG",-1)),("shortbow",150,("LONG",-1)),
    ("dagger",10,("SHORT",1)),("dagger",10.1,("MEDIUM",0)),("dagger",20,("MEDIUM",0)),
    ("dagger",20.1,("LONG",-1)),("dagger",30,("LONG",-1)),
    ("longbow",210,("LONG",-1)),("crossbow",180,("LONG",-1)),
])
def test_exact_range_boundaries(weapon,distance,expected):
    assert range_band(weapon,distance)==expected


@pytest.mark.parametrize("weapon,distance",[("shortbow",150.1),("dagger",30.1)])
def test_outside_max(weapon,distance):
    with pytest.raises(UnsupportedRule):
        range_band(weapon,distance)


@pytest.mark.parametrize("face,hit,damage,cursor",[(13,True,4,4),(12,False,0,3)])
def test_shortbow_hit_miss_dex_range_and_ammo(face,hit,damage,cursor):
    e,src=make((6,2,face,4))
    d=e.next_decision()
    assert d.actor_id=="sho-rembo" and src.cursor==2
    assert e._active_phase.value=="MISSILE"
    assert d.allowed_targets==("orc-01","orc-02","orc-03")
    assert journal(e,"ROUND_INTENTIONS_ACCEPTED")[0].seq < journal(e,"SIDE_INITIATIVE")[0].seq
    c=cmd(e,d,"orc-01")
    result=e.submit(c)
    assert result["hit"] is hit and result["damage"]==damage
    event=journal(e,"MISSILE_RESOLVED")[0]
    assert event.phase=="MISSILE" and event.details["range_band"]=="SHORT"
    assert event.details["modified_hit"]==face+1 and event.details["needed_hit"]==14
    assert event.details["ammunition"]["scope"]=="MOCK_ENCOUNTER_ONLY"
    assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
    assert e.snapshot()["hp"]["orc-01"]==6-damage and src.cursor==cursor
    with pytest.raises(CombatError):
        e.submit(c)
    assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3 and src.cursor==cursor


def test_dagger_ordinary_before_delayed_bow_late_target():
    e,src=make((6,2,20,4,20,3),extended=True)
    # Set orc1 to low HP in an independently authored test via first hit? 
    # Ralt's 4 damage kills orc2; Sho chooses current live orc3.
    d=e.next_decision()
    assert d.actor_id=="ralt"
    e.submit(cmd(e,d,"orc-02"))
    assert e.snapshot()["hp"]["orc-02"]==0
    d=e.next_decision()
    assert d.actor_id=="sho-rembo" and "orc-02" not in d.allowed_targets
    e.submit(cmd(e,d,"orc-03"))
    events=journal(e,"MISSILE_RESOLVED")
    assert [x.actor_id for x in events]==["ralt","sho-rembo"]
    assert events[0].details["damage_roll"]["sides"]==4
    assert events[1].details["damage_roll"]["sides"]==6
    assert src.cursor==6
    assert [x.details["delayed"] for x in journal(e,"INITIATIVE_LANE_STARTED")]==[False,True]


@pytest.mark.parametrize("fault",["range","los","missing","cover","unknown-cover"])
def test_illegal_target_rejected_without_dice_or_ammo(fault):
    def edit(f,scene):
        bg=f.definition.battleground
        g=bg.spatial_snapshot
        key=("orc-01","sho-rembo")
        edges=tuple((replace(x,distance_ft=151) if fault=="range" else replace(x,has_line_of_sight=False)
                     if fault=="los" else x) if x.key==key else x for x in g.edges
                    if not(fault=="missing" and x.key==key))
        if fault=="cover":
            scene=replace(scene,cover=tuple(replace(c,blocked=True) if (c.attacker,c.target)==("sho-rembo","orc-01") else c for c in scene.cover))
        if fault=="unknown-cover":
            scene=replace(scene,cover=tuple(c for c in scene.cover if (c.attacker,c.target)!=("sho-rembo","orc-01")))
        return replace(f,definition=replace(f.definition,battleground=replace(bg,spatial_snapshot=replace(g,edges=edges)))),scene
    e,src=make(edit=edit)
    d=e.next_decision()
    assert "orc-01" not in d.allowed_targets
    before=(e.snapshot(),e.ammunition_snapshot(),e.journal(),src.cursor)
    with pytest.raises(CombatError):
        e.submit(cmd(e,d,"orc-01"))
    assert (e.snapshot(),e.ammunition_snapshot(),e.journal(),src.cursor)==before


@pytest.mark.parametrize("fault",["empty","incomplete","wrong-weapon","forged-hands"])
def test_invalid_preinitiative_no_rng(fault):
    f,scene=missile_test_battle()
    initial=plans(f.definition,f.profile,1)
    if fault=="incomplete":
        initial=initial[:-1]
    elif fault=="wrong-weapon":
        initial=tuple(replace(i,weapon_ref="longbow") if i.actor_id=="sho-rembo" else i for i in initial)
    elif fault=="forged-hands":
        initial=tuple(replace(i,hands_required=1) if i.actor_id=="sho-rembo" else i for i in initial)
    e,src=make(edit=lambda f,s:(f,replace(s,ammunition=(("sho-rembo","shortbow",0),)) if fault=="empty" else s),
               plan=lambda _:initial)
    before=e.ammunition_snapshot()
    assert e.next_decision() is None and src.cursor==0 and e.version==0
    assert e.ammunition_snapshot()==before and journal(e,"ROUND_INTENTIONS_REJECTED")


def test_round_two_switch_to_handaxe_no_delay():
    f,scene=missile_test_battle()
    e,src=make((6,2,1,6,2,20,3),plan=lambda rnd:plans(f.definition,f.profile,rnd,switch=True))
    first=e.next_decision()
    e.submit(cmd(e,first,"orc-02"))
    for _ in range(5):
        d=e.next_decision()
        assert d.round_index==1
        e.submit(cmd(e,d))
    d=e.next_decision()
    while d.actor_id!="sho-rembo":
        assert d.round_index==2
        e.submit(cmd(e,d))
        d=e.next_decision()
    assert e._active_phase.value=="MELEE" and e.declared_action(d.actor_id)=="ATTACK_MELEE"
    e.submit(cmd(e,d,"orc-01"))
    assert journal(e,"MELEE_RESOLVED")[-1].details["weapon_id"]=="handaxe"
    assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
    assert len(journal(e,"SIDE_INITIATIVE"))==2


def test_stale_pending_graph_and_replay():
    e,src=make()
    d=e.next_decision()
    before=e.ammunition_snapshot()
    g=e.spatial_provider
    node=next(n for n in g.snapshot().nodes if n.entity_id=="sho-rembo")
    g.update_nodes((node,),(SpatialEdge("sho-rembo","orc-01",200,True,False),),expected_version=1)
    for c in (cmd(e,d,"orc-01"),replace(cmd(e,d,"orc-02"),expected_version=99),
              replace(cmd(e,d,"orc-02"),session_id="foreign")):
        with pytest.raises(CombatError):
            e.submit(c)
    assert e.ammunition_snapshot()==before and e.version==0 and src.cursor==2


def test_existing_http_gateway_fixture_and_reset():
    f,scene=missile_test_battle()
    service=CombatSessionService(battle_fixtures=(f,),missile_context_factory=missile_test_context,
                                roll_source_factory=lambda:FixedRollSource((6,2,13,4,6,2,1)))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=service)
    with TestClient(app) as client:
        def start():
            return client.post("/api/turn",json={"session_id":"s1","combat":{"kind":"START","fixture_id":f.fixture_id}}).json()
        initial=start()["combat"]
        assert initial["phase_label"]=="MISSILE"
        assert initial["next_decision"]["actor_id"]=="sho-rembo"
        assert "missile" in initial["next_decision"]["prompt"]
        after=act(client,initial,"Orc 1",action_id="shoot")
        assert after["status"]=="NEEDS_PLAYER_INPUT"
        entries=[x for x in after["combat"]["new_log_entries"] if x["kind"]=="MISSILE_RESOLVED"]
        assert len(entries)==1 and entries[0]["roll"]["attack_total"]==14
        assert "defender_ac" not in json.dumps(after) and "ammunition" not in json.dumps(after)
        e=service._sessions["s1"].engine
        assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
        result=client.post("/api/turn",json={"session_id":"s1","combat":{"kind":"RESET",
            "fixture_id":f.fixture_id,"encounter_id":initial["encounter_id"]}}).json()
        assert result["combat"]["phase_label"]=="MISSILE"
        assert service._sessions["s1"].engine.ammunition_snapshot()[("sho-rembo","shortbow")]==4
