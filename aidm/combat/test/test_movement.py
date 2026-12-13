"""DES-018.7 movement oracles; explicit synthetic inputs, no provider or SQL."""
from dataclasses import replace
import pytest
from aidm.geometry import SpatialError, SpatialSnapshot, InanimateDungeonObject, ObjectFootprint
from aidm.computed_geometry import ComputedSpatialProvider, PROVENANCE, CONTACT_FT, ObjectOptics
from aidm.movement import MovementAllowance, MoveIntent, footprint_gap
from aidm.combat.test.test_computed_geometry import node, actor, make, PROFILE, SOURCE

def scene(rows, *, objects=(), shapes=None, complete=True):
    actors=tuple(actor(n.entity_id,d1=5,d2=5) for n in rows if n.kind=="actor") if shapes is None else shapes
    _,snap,spec=make(rows,objects=objects,actors=actors,
                    optics=tuple(ObjectOptics(o.object_id,SOURCE,True) for o in objects),
                    complete=complete)
    return ComputedSpatialProvider(snap,replace(spec,contact_melee=True))

def grant(id, feet=40, round=1, profile=PROFILE):
    return MovementAllowance(id,round,feet,SOURCE,profile)

def move(g,*intents,grants=None,version=1,round=1):
    if grants is None: grants=tuple(grant(i.actor_id) for i in intents)
    return g.move_batch(intents,grants,expected_version=version,round_index=round)

def at(g,id):
    return next(n for n in g.snapshot().nodes if n.entity_id==id)

def test_tie_meets_at_first_contact_and_refreshes_all_pairs():
    g=scene((node("a",0),node("b",25),node("c",0,20)))
    assert g.get_facts("a","b").melee_eligible is False
    old=g.get_facts("c","b")
    a,b=move(g,MoveIntent("a",(25,0,0)),MoveIntent("b",(0,0,0)))
    assert a.actual_feet==pytest.approx(10) and b.actual_feet==pytest.approx(10)
    assert a.stopped_at_contact and b.stopped_at_contact
    assert at(g,"a").x_ft==pytest.approx(10) and at(g,"b").x_ft==pytest.approx(15)
    assert g.get_facts("a","b").melee_eligible is True
    assert g.get_facts("c","b").distance_ft!=old.distance_ft
    assert g.get_facts("c","b").graph_snapshot_version==2
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(0,0,0)))
    assert g.snapshot() is before

def test_unequal_speed_and_cascading_third_actor():
    g=scene((node("a",0),node("b",25),node("c",-20)))
    a,b,c=move(g,MoveIntent("a",(20,0,0)),MoveIntent("b",(15,0,0)),MoveIntent("c",(20,0,0)))
    assert a.stopped_at_contact and b.stopped_at_contact and c.stopped_at_contact
    assert at(g,"a").x_ft==pytest.approx(40/3)
    assert at(g,"b").x_ft-at(g,"a").x_ft==pytest.approx(5)
    assert at(g,"a").x_ft-at(g,"c").x_ft==pytest.approx(5)

def test_stationary_contact_then_departure_and_unobstructed_move():
    g=scene((node("a",0),node("b",10)))
    a,=move(g,MoveIntent("a",(20,0,0)))
    assert a.actual_feet==pytest.approx(5)
    a,=move(g,MoveIntent("a",(-5,0,0)),version=2)
    assert a.actual_feet==pytest.approx(10) and not a.stopped_at_contact
    assert g.get_facts("a","b").melee_eligible is False

def test_ellipse_orientation_and_swept_obstacle():
    shapes=(actor("a",d1=6,d2=2,angle=90),actor("b",d1=4,d2=2,angle=0))
    g=scene((node("a",0),node("b",10)),shapes=shapes)
    a,=move(g,MoveIntent("a",(15,0,0)))
    assert a.actual_feet==pytest.approx(7,abs=1e-7)
    assert a.stopped_at_contact
    assert footprint_gap((0,0),shapes[0],(3,0),shapes[1])==pytest.approx(0,abs=1e-9)
    o=InanimateDungeonObject("box","crate","crate.v1",SOURCE,footprint=ObjectFootprint(2,4,2),solid=True)
    g=scene((node("a",0),node("box",10,kind="object")),objects=(o,))
    a,=move(g,MoveIntent("a",(20,0,0)))
    assert a.actual_feet==pytest.approx(6.5,abs=1e-7) and a.stopped_at_contact

@pytest.mark.parametrize("dest,feet,maneuver",[((301,0,0),400,"NORMAL"),((1,0,1),40,"NORMAL"),((11,0,0),10,"NORMAL"),((6,0,0),10,"FIGHTING_WITHDRAWAL")])
def test_invalid_path_is_atomic(dest,feet,maneuver):
    g=scene((node("a",0),node("b",50)))
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",dest,maneuver),grants=(grant("a",feet),))
    assert g.snapshot() is before

@pytest.mark.parametrize("grants", [(),(grant("a",round=2),),(grant("a",profile="foreign"),),(grant("a"),grant("a"))])
def test_missing_stale_or_duplicate_authority(grants):
    g=scene((node("a",0),node("b",50)))
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(5,0,0)),grants=grants)
    assert g.snapshot() is before

def test_noop_withdrawal_and_invalid_declarations():
    g=scene((node("a",0),node("b",50)))
    a,=move(g,MoveIntent("a",(0,0,0)),grants=(grant("a",0),))
    assert a.actual_feet==0 and g.snapshot().graph_snapshot_version==1
    a,=move(g,MoveIntent("a",(5,0,0),"FIGHTING_WITHDRAWAL"),grants=(grant("a",10),))
    assert a.actual_feet==5
    for args in [("",(0,0,0)),("a",(float("nan"),0,0)),("a",(0,0,0),"BAD")]:
        with pytest.raises(SpatialError): MoveIntent(*args)
    with pytest.raises(SpatialError): grant("a",-1)
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(6,0,0)),MoveIntent("a",(7,0,0)),version=2)

def test_unknown_and_overlapping_scene_fails_closed():
    for g in (scene((node("a",0),node("b",2))),scene((node("a",0),node("b",20)),complete=False),
              scene((node("a",0),node("b",20,z=1))),
              scene((node("a",0),node("b",20)),shapes=(actor("a"),))):
        before=g.snapshot()
        with pytest.raises(SpatialError): move(g,MoveIntent("a",(1,0,0)))
        assert g.snapshot() is before


from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseKind, SurpriseResult, canonical_dice_kit
from aidm.combat.fixtures import canonical_computed_scene
from aidm.combat.initiative import melee_intent
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile, PrototypeReferenceProvider

def movement_engine(faces, *, retreat=False, invalid=False, tied=False):
    base=canonical_computed_scene().encounter
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,stationary_fixture=False)
    bg=base.battleground
    snap=replace(bg.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=20) if n.entity_id.startswith("orc-") else n
        for n in bg.spatial_snapshot.nodes))
    spec=replace(bg.computed_scene,reach=(),contact_melee=True)
    d=replace(base,battleground=replace(bg,spatial_snapshot=snap,computed_scene=spec))
    provider=PrototypeReferenceProvider()
    intents=tuple(melee_intent(provider,a,profile,"ATTACK_MELEE" if a.encounter_actor_id=="alho" else "HOLD") for a in d.members)
    moves=(MoveIntent("alho",(15,0,0) if retreat else (40 if invalid else 18,0,0),"RETREAT" if retreat else "NORMAL"),)
    if tied:
        moves+=(MoveIntent("orc-01",(0,0,0)),)
    grants=tuple(MovementAllowance(i.actor_id,1,40,SOURCE,profile.profile_id) for i in moves)
    src=FixedRollSource(faces)
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","test",profile.profile_id),
        roller=DiceRoller(src),dice=canonical_dice_kit(d),profile=profile,session_id="movement-test",
        round_intentions=lambda _:intents,round_movement=lambda _:(moves,grants))
    return e,src

@pytest.mark.parametrize("faces,tied",[((6,3,20,1),False),((4,4,20,1),True)])
def test_engine_moves_before_attack_and_preserves_single_attack(faces,tied):
    e,s=movement_engine(faces,tied=tied)
    d=e.next_decision()
    assert d is not None and d.actor_id=="alho"
    assert "orc-01" in d.allowed_targets
    assert s.cursor==2
    commits=[x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"]
    assert len(commits)==1
    assert commits[0].details["graph_snapshot_version"]==2
    e.submit(CombatCommand("attack",e.session_id,d.actor_id,d.version,d.token,"ATTACK_MELEE","orc-01"))
    assert s.cursor==4
    assert len([x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"])==1

@pytest.mark.parametrize("kwargs",[{"retreat":True},{"invalid":True}])
def test_engine_rejects_illegal_movement_without_graph_write(kwargs):
    e,s=movement_engine((6,3),**kwargs)
    snap=e.spatial_provider.snapshot()
    assert e.next_decision() is None and e._blocked_reason
    assert e.spatial_provider.snapshot() is snap and e.version==0
    assert not any(x.kind=="MOVEMENT_COMMITTED" for x in e.journal())
