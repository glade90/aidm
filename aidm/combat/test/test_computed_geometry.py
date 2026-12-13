"""DES-018.8 synthetic geometry oracles, no live catalogue/LLM."""
from dataclasses import replace, asdict
from math import nextafter, inf
import json
import pytest

from aidm.geometry import (
    SpatialSnapshot, SpatialNode, SpatialError, SpatialErrorCode, SpatialEdge,
    InanimateDungeonObject, ObjectFootprint, MockSpatialProvider,
)
from aidm.computed_geometry import (
    ActorFootprint, ObjectOptics, ReachInput, CoverInput, ComputedScene,
    ComputedSpatialProvider, PROVENANCE,
)
from aidm.combat.fixtures import canonical_computed_scene, canonical_spatial_three_vs_three
from aidm.combat.missile import MissileScene, CoverFact, shot_facts
from aidm.combat.rules_reference import UnsupportedRule, RuleProfile
from aidm.combat.test.test_engine import make_engine
from aidm.combat.engine import CombatError

PROFILE = "synthetic.profile.v1"
CONTEXT = "synthetic.reach.v1"
SOURCE = "synthetic.approved.oracle"


def node(id, x, y=0, z=0, kind="actor", frame="local"):
    return SpatialNode(id,kind,"scene",frame,x,y,z)


def actor(id, height=6, short=False, d1=2, d2=2, angle=0):
    return ActorFootprint(id,SOURCE,d1,d2,angle,height,short)


def reach(a,b,limit=5,version=1):
    return ReachInput(a,b,limit,SOURCE,PROFILE,CONTEXT,version)


def cover(a,b,classification="NONE",penalty=0,version=1):
    return CoverInput(a,b,classification,penalty,SOURCE,PROFILE,version)


def make(nodes=None, *, objects=(), actors=(), optics=(), reaches=(), covers=(),
         complete=True, version=1):
    nodes = (node("a",0),node("b",10)) if nodes is None else nodes
    snap = SpatialSnapshot(version,nodes,(),PROVENANCE,objects)
    spec = ComputedScene((-300,-300,-300),(300,300,300),complete,PROFILE,CONTEXT,
                         actors,optics,reaches,covers)
    return ComputedSpatialProvider(snap,spec),snap,spec


def test_distance_only_and_unknown_reach_independent():
    g,_,_ = make((node("a",0),node("b",3,4),node("c",0,0,12)),
                 actors=(actor("a"),actor("b"),actor("c")))
    assert g.get_facts("a","b").distance_ft == 5
    assert g.get_facts("b","a").distance_ft == 5
    assert g.get_facts("a","c").distance_ft == 12
    assert g.get_facts("b","c").distance_ft == 13
    assert g.get_facts("a","b").melee_eligible is None
    with pytest.raises(SpatialError) as e:
        g.get_relation("a","b")
    assert e.value.code is SpatialErrorCode.UNKNOWN_RELATION


@pytest.mark.parametrize("d,expected",[(5,True),(nextafter(5,inf),False)])
def test_directional_exact_reach(d,expected):
    g,_,_ = make((node("a",0),node("b",d)),
                 reaches=(reach("a","b"),reach("b","a",4)))
    f = g.get_facts("a","b")
    assert f.melee_eligible is expected and f.has_line_of_sight is True
    assert g.get_facts("b","a").melee_eligible is False
    assert g.get_relation("a","b").melee_eligible is expected
    assert f.reach_source_ref==SOURCE


def obstacle(y=0, opacity=True, footprint=True, complete=True, *, hidden=False):
    obj=InanimateDungeonObject("o","crate","crate.v1",SOURCE,
        publicly_visible=not hidden,player_description="A crate.",
        footprint=ObjectFootprint(2,2,2) if footprint else None,
        solid=True,hidden_traits=("private-trait",))
    return make((node("a",0),node("b",10),node("o",5,y,kind="object")),
                objects=(obj,),actors=(actor("a"),actor("b")),
                optics=(ObjectOptics("o",SOURCE,opacity),), complete=complete)


@pytest.mark.parametrize("y,opaque,footprint,complete,expected",[
    (0,True,True,True,False),(3,True,True,True,True),
    (1,True,True,True,False),(0,False,True,True,True),
    (0,None,True,True,None),(3,None,True,True,True),
    (0,True,False,True,None),(3,True,True,False,None),
    (0,True,True,False,False),(0,False,False,True,True),
])
def test_box_los_contact_unknown_completeness(y,opaque,footprint,complete,expected):
    g,_,_=obstacle(y,opaque,footprint,complete)
    f=g.get_facts("a","b")
    assert f.has_line_of_sight is expected
    assert f.distance_ft==10
    if expected is False:
        assert f.cover_classification=="BLOCKED"
    assert g.get_facts("a","o").has_line_of_sight is (True if complete else None)


@pytest.mark.parametrize("short,height,observer_height,y,expected",[
    (False,6,3,0,False),(True,3,6,0,True),
    (True,4,6,0,True),(True,3,3,0,False),
    (True,3,None,0,None),(None,3,6,0,None),
    (False,6,6,4,True),
])
def test_actor_obstruction_generic_verified_short_exception(short,height,observer_height,y,expected):
    nodes=(node("a",0),node("b",10),node("intervening",5,y))
    g,_,_=make(nodes,actors=(actor("a",observer_height),actor("b",6),
                              actor("intervening",height,short)))
    assert g.get_facts("a","b").has_line_of_sight is expected
    assert g.get_facts("a","intervening").has_line_of_sight is True


def test_directional_actor_obstruction_and_explicit_ellipse_orientation():
    nodes=(node("short-observer",0),node("tall-observer",10),node("blocker",5))
    g,_,_=make(nodes,actors=(actor("short-observer",3,True),actor("tall-observer",6),
                              actor("blocker",4,True)))
    assert g.get_facts("short-observer","tall-observer").has_line_of_sight is False
    assert g.get_facts("tall-observer","short-observer").has_line_of_sight is True
    nodes=(node("a",0),node("b",10),node("blocker",5,2))
    flat,_,_=make(nodes,actors=(actor("blocker",d1=6,d2=2,angle=0),))
    upright,_,_=make(nodes,actors=(actor("blocker",d1=6,d2=2,angle=90),))
    assert flat.get_facts("a","b").has_line_of_sight is True
    assert upright.get_facts("a","b").has_line_of_sight is False


def test_missing_occupancy_and_nonplanar_intersection_are_unknown():
    nodes=(node("a",0),node("b",10,z=2),node("blocker",5))
    g,_,_=make(nodes)
    assert g.get_facts("a","b").has_line_of_sight is None
    g,_,_=make(nodes,actors=(actor("blocker"),))
    assert g.get_facts("a","b").has_line_of_sight is None


@pytest.mark.parametrize("distance,band",[
    (50,"SHORT"),(nextafter(50,inf),"MEDIUM"),(100,"MEDIUM"),
    (nextafter(100,inf),"LONG"),(150,"LONG"),(nextafter(150,inf),None),
])
def test_ordered_cover_adapter_existing_missile_ranges(distance,band):
    g,_,_=make((node("a",0),node("b",distance)),
                 covers=(cover("a","b","PARTIAL",-2),cover("b","a")))
    # Legacy cover deliberately contradictory; computed path must ignore it.
    scene=MissileScene((),(CoverFact("a","b",0,blocked=True),))
    assert g.get_facts("a","b").melee_eligible is None
    assert g.get_facts("a","b").cover_penalty==-2
    assert g.get_facts("b","a").cover_penalty==0
    args=dict(target_immobile=False,profile_ref=PROFILE)
    if band is None:
        with pytest.raises(UnsupportedRule):
            shot_facts(scene,g,"a","b","shortbow",**args)
    else:
        fact,cf,actual,_=shot_facts(scene,g,"a","b","shortbow",**args)
        assert cf.penalty==-2 and actual==band and fact.distance_ft==distance
    with pytest.raises(UnsupportedRule):
        shot_facts(scene,g,"a","b","shortbow",profile_ref=PROFILE)
    with pytest.raises(UnsupportedRule):
        shot_facts(scene,g,"a","b","shortbow",target_immobile=False,profile_ref="foreign")


@pytest.mark.parametrize("classification,penalty",[("PARTIAL",None),("UNKNOWN",None),("BLOCKED",None)])
def test_unknown_or_blocked_cover_prevents_shot(classification,penalty):
    g,_,_=make(covers=(cover("a","b",classification,penalty),))
    with pytest.raises(UnsupportedRule):
        shot_facts(MissileScene((),()),g,"a","b","shortbow",
                   target_immobile=False,profile_ref=PROFILE)


def test_close_range_uses_explicit_current_mobility_not_geometry():
    g,_,_=make((node("a",0),node("b",4)),covers=(cover("a","b"),))
    with pytest.raises(UnsupportedRule):
        shot_facts(MissileScene((),()),g,"a","b","shortbow",
                   target_immobile=False,profile_ref=PROFILE)
    _,cf,band,_=shot_facts(MissileScene((),()),g,"a","b","shortbow",
                          target_immobile=True,profile_ref=PROFILE)
    assert cf.target_immobile and band=="SHORT"


def test_atomic_refresh_recalculates_third_party_and_rejects_stale_rule_facts():
    g,snap,spec=obstacle(hidden=True)
    old=g.get_facts("a","b")
    assert old.has_line_of_sight is False
    moved=replace(snap.nodes[-1],y_ft=4)
    next_snap=replace(snap,graph_snapshot_version=2,nodes=(*snap.nodes[:-1],moved))
    stale=replace(spec,cover=(cover("a","b"),))
    with pytest.raises(SpatialError) as exc:
        g.replace_scene(next_snap,stale,expected_version=1)
    assert exc.value.code is SpatialErrorCode.STALE_VERSION
    assert g.snapshot() is snap and g.get_facts("a","b")==old
    fresh=replace(spec,cover=(cover("a","b",version=2),))
    g.replace_scene(next_snap,fresh,expected_version=1)
    assert g.get_facts("a","b").has_line_of_sight is True
    assert g.get_facts("a","b").cover_penalty==0
    with pytest.raises(SpatialError):
        g.get_facts("a","b",expected_version=1)
    with pytest.raises(SpatialError):
        g.replace_scene(next_snap,fresh,expected_version=1)
    with pytest.raises(SpatialError):
        g.update_nodes((moved,),(),expected_version=2)
    assert g.snapshot() is next_snap


def test_player_safe_ordered_projection_omits_hidden_object_and_private_facts():
    g,_,_=obstacle(hidden=True)
    scope=frozenset(("a","b","o"))
    view=g.player_safe_computed_scene(visible_entity_ids=scope)
    assert {n.entity_id for n in view.nodes}=={"a","b"}
    assert view.objects==() and view.relations==()
    view=g.player_safe_computed_scene(visible_entity_ids=scope,
        visible_relation_keys=frozenset((("a","o"),("a","b"))))
    assert [(r.observer,r.target) for r in view.relations]==[("a","b")]
    raw=json.dumps(asdict(view))
    assert "private-trait" not in raw and "source_ref" not in raw
    assert "cover_penalty" not in raw
    assert not g.player_safe_scene(visible_entity_ids=scope).edges


def test_invalid_contexts_and_legacy_separation():
    g,snap,spec=make()
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(replace(snap,provenance="AUTHORED_TEST"),spec)
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(replace(snap,edges=(SpatialEdge("a","b",5,True,True),)),spec)
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(replace(snap,nodes=(snap.nodes[0],replace(snap.nodes[1],frame_id="foreign"))),spec)
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(replace(snap,nodes=(snap.nodes[0],replace(snap.nodes[1],x_ft=301))),spec)
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(snap,replace(spec,reach=(reach("a","missing"),)))
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(snap,replace(spec,reach=(replace(reach("a","b"),profile_ref="wrong"),)))
    with pytest.raises(SpatialError):
        ComputedSpatialProvider(snap,replace(spec,reach=(replace(reach("a","b"),context_ref="wrong"),)))
    for a,b in (("missing","b"),("a","a")):
        with pytest.raises(SpatialError):
            g.get_facts(a,b)
    legacy=canonical_spatial_three_vs_three().encounter.battleground.spatial_provider()
    assert type(legacy) is MockSpatialProvider and legacy.get_relation("alho","orc-01").distance_ft==5


def test_actual_engine_uses_explicit_computed_melee_and_legacy_untouched():
    definition=canonical_computed_scene().encounter
    engine,source=make_engine([6,2],definition=definition)
    assert isinstance(engine.spatial_provider,ComputedSpatialProvider)
    assert engine._melee_eligible("alho","orc-01")
    assert not engine._melee_eligible("alho","orc-02")
    assert source.cursor==0
    d=engine.next_decision()
    assert d.actor_id=="alho"
    assert source.cursor==2
    with pytest.raises(CombatError):
        make_engine(definition=definition,profile=replace(RuleProfile(),profile_id="foreign"))
