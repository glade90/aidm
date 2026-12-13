"""DES-018.5 technical object/graph acceptance; no gameplay or source inference."""
from dataclasses import asdict, replace
import json

import pytest

from aidm.combat.fixtures import canonical_object_scene, canonical_spatial_three_vs_three
from aidm.geometry import (
    InanimateDungeonObject, ObjectEffect, ObjectFootprint,
    MockSpatialProvider, SpatialEdge, SpatialError, SpatialErrorCode, SpatialNode, SpatialSnapshot,
)


def object_record(**changes):
    return replace(InanimateDungeonObject(
        "object-a", "table", "synthetic.table.v1", "synthetic.author",
        publicly_visible=True, player_description="A wooden table."),
        **changes)


@pytest.mark.parametrize("kind", ("table", "bookshelf", "door", "crate", "rock"))
def test_generic_object_has_no_door_semantics_and_unknown_is_preserved(kind):
    obj = object_record(object_kind=kind)
    assert obj.object_kind == kind
    assert obj.footprint is None and obj.solid is None and obj.cover_candidate is None
    assert obj.material is None and obj.physical_condition is None
    for field in ("x_ft", "y_ft", "z_ft", "is_open", "is_locked", "is_held", "hp"):
        assert not hasattr(obj, field)


def test_instances_and_generic_effects_are_independent():
    a = object_record(material="wood", footprint=ObjectFootprint(6, 3))
    b = replace(a, object_id="object-b")
    effect = ObjectEffect("effect-1", "synthetic.effect.v1", "synthetic.rule.v1", 4510)
    changed = replace(a, physical_condition="scratched", effects=(effect,),
                      interaction_refs=("future.inspect.v1",))
    assert a.object_id == changed.object_id != b.object_id
    assert a.definition_ref == b.definition_ref == changed.definition_ref
    assert a.effects == b.effects == () and changed.effects == (effect,)
    assert a.physical_condition is b.physical_condition is None
    assert changed.footprint.height_ft is None
    with pytest.raises(AttributeError):
        a.material = "stone"
    assert replace(changed, effects=()).effects == ()


@pytest.mark.parametrize("bad", (0, -1, True, "5", float("inf"), float("nan"), 10**1000))
def test_invalid_footprint_dimensions(bad):
    with pytest.raises(SpatialError):
        ObjectFootprint(bad, 2)
    with pytest.raises(SpatialError):
        ObjectFootprint(2, 2, bad)


@pytest.mark.parametrize("changes", (
    {"object_id":""}, {"definition_ref":""}, {"source_ref":None},
    {"publicly_visible":1}, {"material":""}, {"solid":1}, {"cover_candidate":"yes"},
    {"footprint":(2,2)}, {"hidden_traits":["private"]},
    {"hidden_traits":("private","private")}, {"interaction_refs":(" ",)},
    {"effects":[]}, {"effects":("effect",)},
    {"effects":(ObjectEffect("e","ref","src"),ObjectEffect("e","other","src"))},
))
def test_invalid_object_records(changes):
    with pytest.raises(SpatialError):
        object_record(**changes)


@pytest.mark.parametrize("args", (("", "ref", "src", None), ("e","ref","src",-1),
                                   ("e","ref","src",True), ("e","ref","src",1.5)))
def test_invalid_effect_metadata(args):
    with pytest.raises(SpatialError):
        ObjectEffect(*args)


def test_mock_scene_preserves_legacy_graph_and_adds_only_authored_nodes():
    old = canonical_spatial_three_vs_three().encounter.battleground.spatial_snapshot
    ground = canonical_object_scene().encounter.battleground
    snap = ground.spatial_snapshot
    assert snap.nodes[:len(old.nodes)] == old.nodes
    assert snap.edges == old.edges and old.objects == ()
    assert len(snap.nodes) == 11 and len(snap.objects) == 4
    assert snap.provenance == "AUTHORED_TEST_OBJECT_SCENE"
    assert {o.object_kind for o in snap.objects} == {"table", "crate", "rock"}
    by_id = {o.object_id:o for o in snap.objects}
    assert by_id["test-rock"].footprint is None and by_id["test-rock"].solid is None
    provider = ground.spatial_provider()
    assert provider.get_relation("alho","orc-01") == MockSpatialProvider(old).get_relation("alho","orc-01")
    with pytest.raises(SpatialError) as info:
        provider.get_relation("alho","test-crate")
    assert info.value.code is SpatialErrorCode.UNKNOWN_RELATION
    # Placement lives solely in the node, not the object record.
    moved = replace(next(n for n in snap.nodes if n.entity_id=="test-crate"), x_ft=99)
    new = provider.update_nodes((moved,), (), expected_version=1)
    assert new.objects == snap.objects and new.graph_snapshot_version == 2
    assert ground.spatial_provider().snapshot() == snap
    assert next(n for n in new.nodes if n.entity_id=="test-crate").x_ft == 99
    assert next(n for n in snap.nodes if n.entity_id=="test-crate").x_ft == 12


def test_object_binding_requires_unique_existing_object_node():
    obj = object_record()
    node = SpatialNode(obj.object_id, "object", "area", "frame", 1,2,0)
    assert SpatialSnapshot(1,(node,),(),objects=(obj,)).objects == (obj,)
    for invalid in (
        lambda: SpatialSnapshot(1,(),(),objects=(obj,)),
        lambda: SpatialSnapshot(1,(replace(node,kind="actor"),),(),objects=(obj,)),
        lambda: SpatialSnapshot(1,(node,),(),objects=(obj,obj)),
        lambda: SpatialSnapshot(1,(node,),(),objects=[obj]),
        lambda: SpatialSnapshot(1,(node,),(),objects=("wrong",)),
    ):
        with pytest.raises(SpatialError):
            invalid()


def test_safe_projection_excludes_private_object_metadata_and_unauthorised_edges():
    snap = canonical_object_scene().encounter.battleground.spatial_snapshot
    objects = tuple(replace(o, effects=(ObjectEffect("e","secret-spell","secret-source"),),
                            appearance="private-appearance", knowledge_ref="private-knowledge",
                            hidden_traits=("private-trait",))
                    if o.object_id=="test-crate" else o for o in snap.objects)
    # A private obstacle edge must never escape even if its pair is requested.
    hidden_edge = SpatialEdge("alho","test-hidden-crate",1,False,False)
    provider = MockSpatialProvider(replace(snap,objects=objects,edges=snap.edges+(hidden_edge,)))
    ids = frozenset(n.entity_id for n in snap.nodes)
    visible = provider.player_safe_scene(visible_entity_ids=ids,expected_version=1)
    assert visible.edges == ()  # even visible endpoints do not authorise relation facts
    assert "test-hidden-crate" not in {n.entity_id for n in visible.nodes}
    assert {o.object_id for o in visible.objects} == {"test-object","test-crate","test-rock"}
    public_text = json.dumps(asdict(visible))
    for private in ("test-hidden-crate","synthetic-hidden-content","private-trait",
                    "private-knowledge","private-appearance","secret-spell","secret-source",
                    "definition_ref","footprint","cover_candidate","AUTHORED_TEST_OBJECT_SCENE"):
        assert private not in public_text
    assert "A wooden crate." in public_text
    allowed = provider.player_safe_scene(
        visible_entity_ids=frozenset(("alho","evro","test-hidden-crate")),
        visible_relation_keys=frozenset((("alho","evro"),hidden_edge.key)))
    assert len(allowed.nodes)==2 and len(allowed.edges)==1 and allowed.objects==()
    assert allowed.edges[0].key==("alho","evro")
    assert provider.snapshot().objects == objects
    with pytest.raises(SpatialError) as info:
        provider.player_safe_scene(visible_entity_ids=ids,expected_version=2)
    assert info.value.code is SpatialErrorCode.STALE_VERSION
    with pytest.raises(SpatialError):
        provider.player_safe_scene(visible_entity_ids=set(ids))
    with pytest.raises(SpatialError):
        provider.player_safe_scene(visible_entity_ids=ids,
                                   visible_relation_keys=frozenset((("evro","alho"),)))


def test_unclassified_legacy_object_is_not_implicitly_public():
    snap = canonical_spatial_three_vs_three().encounter.battleground.spatial_snapshot
    public = MockSpatialProvider(snap).player_safe_scene(
        visible_entity_ids=frozenset(n.entity_id for n in snap.nodes))
    assert all(n.kind!="object" for n in public.nodes) and public.objects==()


def test_explicit_discovery_and_round_trip_are_trusted_fixture_operations():
    snap = canonical_object_scene().encounter.battleground.spatial_snapshot
    discovered = tuple(replace(o, publicly_visible=True, player_description="A second crate.")
                       if o.object_id=="test-hidden-crate" else o for o in snap.objects)
    fresh = replace(snap,objects=discovered)
    scope = frozenset(("test-hidden-crate",))
    public = MockSpatialProvider(fresh).player_safe_scene(visible_entity_ids=scope)
    assert public.objects[0].description == "A second crate."
    assert MockSpatialProvider(snap).player_safe_scene(visible_entity_ids=scope).objects == ()
    # Typed fixture round-trip, not a new persistence/restore protocol.
    assert replace(fresh) == fresh
    assert json.loads(json.dumps(asdict(fresh)))["objects"][3]["object_id"] == "test-hidden-crate"
