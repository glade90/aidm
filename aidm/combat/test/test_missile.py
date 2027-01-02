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
    first_attack=journal(e,"MISSILE_RESOLVED")[0].details["attack_display_context"]
    later_attack=journal(e,"MELEE_RESOLVED")[-1].details["attack_display_context"]
    assert first_attack["weapon_ref"]=="shortbow" and later_attack["weapon_ref"]=="handaxe"
    assert first_attack["weapon_label"]!=later_attack["weapon_label"]
    assert first_attack["weapon_label"] in first_attack["text"]
    assert later_attack["weapon_label"] in later_attack["text"]
    # Historical display is read from the committed event, not current loadout.
    full,_=CombatSessionService._public_events(e,0)
    assert next(x for x in full if x["kind"]=="MISSILE_RESOLVED")["text"].startswith(first_attack["text"])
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
        assert len(entries)==1 and entries[0]["calculations"][0]=="d20 13 + 1 (short range) = 14"
        assert "defender_ac" not in json.dumps(after) and "MOCK_ENCOUNTER_ONLY" not in json.dumps(after)
        # The party's own remaining stock is shown (DES-001.3.2); the private shot receipt is not.
        sho=next(c for c in after["combat"]["geoviewer"]["combatants"] if c["actor_id"]=="sho-rembo")
        assert sho["details"]["ammunition"]==[{"weapon":"Shortbow","remaining":3}]
        e=service._sessions["s1"].engine
        assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
        result=client.post("/api/turn",json={"session_id":"s1","combat":{"kind":"RESET",
            "fixture_id":f.fixture_id,"encounter_id":initial["encounter_id"]}}).json()
        assert result["combat"]["phase_label"]=="MISSILE"
        assert service._sessions["s1"].engine.ammunition_snapshot()[("sho-rembo","shortbow")]==4


@pytest.mark.parametrize("rolls,order",[
    ((5,3),("sho-rembo","orc-01")),
    ((3,5),("orc-01","sho-rembo")),
    ((4,4),("sho-rembo","orc-01")),
])
def test_opposed_devices_same_delayed_lane_and_original_d6(rolls,order):
    from aidm.battle_registry import prepare_dice
    from aidm.combat.state import EquipmentRef
    def edit(f,scene):
        d=f.definition
        force=d.opposing_forces[0]
        foe=replace(force.side.members[0],hp_current=1,
                    equipped_items=(EquipmentRef("crossbow","Crossbow","synthetic.opposed"),),
                    wielded_weapon_ref="crossbow")
        party=replace(d.party,side=replace(d.party.side,members=tuple(
            replace(a,hp_current=1) if a.encounter_actor_id=="sho-rembo" else a for a in d.party.members)))
        d=replace(d,party=party,opposing_forces=(replace(force,side=replace(
            force.side,members=(foe,*force.side.members[1:]))),))
        # An archer in melee cannot shoot (DES-001.3.2, COMBAT-013): this duel is fought at a distance.
        graph=d.battleground.spatial_snapshot
        graph=replace(graph,edges=tuple(replace(x,distance_ft=20,melee_eligible=False)
            if "orc-01" in (x.entity_a,x.entity_b) and {x.entity_a,x.entity_b}&{"alho","evro"} else x for x in graph.edges))
        d=replace(d,battleground=replace(d.battleground,spatial_snapshot=graph))
        return replace(f,definition=d,dice=prepare_dice(d,f.profile)),replace(
            scene,ammunition=(*scene.ammunition,("orc-01","crossbow",2)))
    f,scene=edit(*missile_test_battle())
    def intentions(rnd):
        base=plans(f.definition,f.profile,rnd)
        actor=f.definition.opposing_forces[0].side.members[0]
        return tuple(replace(missile_intent(PrototypeReferenceProvider(),actor,f.profile,"crossbow"),provenance="AGENT")
                     if i.actor_id=="orc-01" else i for i in base)
    e,src=make((*rolls,20,6,20,6),edit=edit,plan=intentions)
    first=e.next_decision()
    assert first.actor_id==order[0] and src.cursor==2
    targets={"sho-rembo":"orc-01","orc-01":"sho-rembo"}
    if rolls[0]==rolls[1]:
        assert e.submit(cmd(e,first,targets[first.actor_id]))["pending_simultaneous_resolution"]
        assert e.snapshot()["hp"]["orc-01"]==1 and e.snapshot()["hp"]["sho-rembo"]==1
        second=e.next_decision()
        assert second.actor_id==order[1]
        e.submit(cmd(e,second,targets[second.actor_id]))
        assert e.snapshot()["hp"]["orc-01"]==1 and e.snapshot()["hp"]["sho-rembo"]==1
        e.next_decision()
        assert e.snapshot()["hp"]["orc-01"]==0 and e.snapshot()["hp"]["sho-rembo"]==0
        assert [x.actor_id for x in journal(e,"MISSILE_RESOLVED")]==list(order)
        assert src.cursor==6 and len(journal(e,"SIMULTANEOUS_EXCHANGE_COMMITTED"))==1
    else:
        e.submit(cmd(e,first,targets[first.actor_id]))
        nxt=e.next_decision()
        assert nxt.actor_id!=order[1]  # casualty cannot shoot in non-tie
        assert e.snapshot()["hp"][targets[first.actor_id]]==0
        assert len(journal(e,"MISSILE_RESOLVED"))==1 and src.cursor==4
    assert len(journal(e,"SIDE_INITIATIVE"))==1
    lane=journal(e,"INITIATIVE_LANE_STARTED")[0]
    assert lane.phase=="MISSILE" and lane.details["delayed"]


def test_no_legal_target_skips_without_spending():
    def edit(f,scene):
        bg=f.definition.battleground
        graph=bg.spatial_snapshot
        edges=tuple(replace(x,has_line_of_sight=False) if "sho-rembo" in x.key else x
                    for x in graph.edges)
        return replace(f,definition=replace(f.definition,battleground=replace(bg,
            spatial_snapshot=replace(graph,edges=edges)))),scene
    e,src=make((6,2),edit=edit)
    d=e.next_decision()
    assert d.actor_id=="alho" and e._active_phase.value=="MELEE"
    assert src.cursor==2 and e.ammunition_snapshot()[("sho-rembo","shortbow")]==4
    assert len(journal(e,"NO_LEGAL_MISSILE_TARGET"))==1
    assert not journal(e,"MISSILE_RESOLVED")


def test_cover_dex_and_no_strength_in_damage():
    from aidm.combat.state import AbilityValue
    def edit(f,scene):
        d=f.definition
        members=tuple(replace(a,ability_scores=tuple(
            replace(v,source_value=18) if v.name in ("DEX","STR") else v for v in a.ability_scores))
            if a.encounter_actor_id=="sho-rembo" else a for a in d.party.members)
        scene=replace(scene,cover=tuple(replace(c,penalty=-2) if (c.attacker,c.target)==("sho-rembo","orc-03")
                                        else c for c in scene.cover))
        return replace(f,definition=replace(d,party=replace(d.party,side=replace(d.party.side,members=members)))),scene
    e,src=make((6,2,14,2),edit=edit)
    d=e.next_decision()
    result=e.submit(cmd(e,d,"orc-03"))
    assert result["hit"] and result["damage"]==2
    details=journal(e,"MISSILE_RESOLVED")[0].details
    assert [x["amount"] for x in details["hit_components"]]==[3,-1,-2]
    assert details["modified_hit"]==14 and src.cursor==4


def test_exhausted_damage_roll_pauses_without_ammunition_or_hp_commit():
    e,src=make((6,2,20))
    d=e.next_decision()
    before=e.ammunition_snapshot()
    with pytest.raises(CombatError,match="inspect source"):
        e.submit(cmd(e,d,"orc-01"))
    assert e.status().value=="NEEDS_RULING" and e.version==0 and src.cursor==3
    assert e.ammunition_snapshot()==before and e.snapshot()["hp"]["orc-01"]==6
    assert not journal(e,"MISSILE_RESOLVED")
    with pytest.raises(CombatError):
        e.submit(cmd(e,d,"orc-01"))
    assert src.cursor==3


@pytest.mark.parametrize("distance,immobile,weapon,allowed",[
    (4,False,"shortbow",False),(4,True,"shortbow",True),(5,False,"shortbow",True),
    (4,True,"dagger",False),(5,False,"dagger",True),
])
def test_close_range_device_exception(distance,immobile,weapon,allowed):
    from aidm.geometry import MockSpatialProvider,SpatialSnapshot,SpatialNode
    scene=MissileScene((("a",weapon,1),),(CoverFact("a","b",0,target_immobile=immobile),))
    graph=MockSpatialProvider(SpatialSnapshot(1,(SpatialNode("a","actor","room","test",0,0,0),
        SpatialNode("b","actor","room","test",distance,0,0)),(SpatialEdge("a","b",distance,True,False),)))
    if allowed:
        assert shot_facts(scene,graph,"a","b",weapon)[2]=="SHORT"
    else:
        with pytest.raises(UnsupportedRule):
            shot_facts(scene,graph,"a","b",weapon)


def test_merged_dm_query_and_missile_exact_choice_share_pending_state():
    from aidm.combat.test.test_read_only_queries import Transport, reply
    f,scene=missile_test_battle()
    transport=Transport([reply("INFORMATION","Sho-Rembo is wielding Shortbow.",("actor:sho-rembo",))])
    source=FixedRollSource((6,2,13,4,6,2,1))
    service=CombatSessionService(battle_fixtures=(f,),missile_context_factory=missile_test_context,
        roll_source_factory=lambda:source,conversation_agent=transport.agent())
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=service)
    with TestClient(app) as client:
        v=client.post("/api/turn",json={"session_id":"s1","combat":{"kind":"START","fixture_id":f.fixture_id}}).json()["combat"]
        active=service._sessions["s1"]
        engine=active.engine
        before=(engine.snapshot(),engine.journal(),engine._pending,source.cursor,
                engine.ammunition_snapshot(),set(active.seen_actions))
        answer=act(client,v,"what is our archer wielding?",action_id="read-shot")
        assert "Shortbow" in answer["message"]
        assert answer["combat"]["phase_label"]=="MISSILE"
        assert answer["combat"]["next_decision"]==v["next_decision"]
        assert (engine.snapshot(),engine.journal(),engine._pending,source.cursor,
                engine.ammunition_snapshot(),set(active.seen_actions))==before
        facts=json.loads(transport.calls[0]["input"])["facts"]
        assert facts["actor:sho-rembo"]["selected_weapon"]=="Shortbow"
        assert "hp" not in facts["actor:orc-01"]
        # No further model responses exist. Exact UI choice must still shoot,
        # and may reuse the query's action ID without consuming it.
        after=act(client,v,"1",action_id="read-shot")
        assert any(x["kind"]=="MISSILE_RESOLVED" for x in after["combat"]["new_log_entries"])
        assert engine.ammunition_snapshot()[("sho-rembo","shortbow")]==3
        assert len(transport.calls)==1
        assert active.conversation==[]


def test_active_effects_change_a_real_shot_and_never_the_character():
    """DES-006.3 E05/E06: armour class by kind of attack and a signed penalty, through the actual missile resolution."""
    from aidm.bookkeeper.effects import EffectDesk
    from aidm.bookkeeper.test.effect_support import Reader, SOURCES, effect
    from aidm.combat.condition_runtime import CombatConditionRuntime
    from aidm.timekeeping.clock import ClockEventAuthority, GameClock, MENTZER_BASIC_1983

    def shoot(*names, face=13):
        f, scene = missile_test_battle()
        authority = ClockEventAuthority()
        clock = GameClock.create_clock("shot", MENTZER_BASIC_1983, authority, initial_game_seconds=0)
        runtime = CombatConditionRuntime(f.definition, clock=clock, clock_authority=authority)
        desk = EffectDesk(runtime, Reader().interpreter(), sources=SOURCES, classifications={
            a.encounter_actor_id: {"ASHBORN": False} for a in f.definition.members})
        e = CombatEngine(f.definition, surprise=SurpriseResult(SurpriseKind.NONE, f.definition.encounter_id,
            "ENCOUNTER_AGENT", "test.surprise", f.profile.profile_id), roller=DiceRoller(FixedRollSource((6, 2, face, 4))),
            dice=f.dice, profile=f.profile, session_id="missile-test", missile_scene=scene, condition_runtime=runtime,
            effects=desk, round_intentions=lambda rnd: plans(f.definition, f.profile, rnd))
        for n, name in enumerate(names):
            e.apply_effect(effect(name, subject="orc-01"), f"ev-{n}")
        e.submit(cmd(e, e.next_decision(), "orc-01"))
        shot, = journal(e, "MISSILE_RESOLVED")
        return e, shot.details
    e, plain = shoot()
    assert (plain["defender_ac"], plain["needed_hit"], plain["modified_hit"], plain["hit"]) == (6, 14, 14, True)
    e, coated = shoot("TIN-SAINTS-COAT")
    assert (coated["defender_ac"], coated["needed_hit"], coated["hit"]) == (2, 18, False)
    assert e._actors["orc-01"].armor_class_source == 6
    e, warded = shoot("WARD-OF-SALT")
    assert warded["modified_hit"] == 13 and not warded["hit"] and warded["ammunition"]["after"] == 3
    assert [a["amount"] for a in warded["effect_adjustments"]] == [-1]
    assert sum(c["amount"] for c in warded["hit_components"]) == warded["hit_modifier"]["amount"]
    e, _ = shoot("GLOAMHUSK")
    assert journal(e, "EFFECT_ENDED")[0].details["reason"] == "IS_HIT"
