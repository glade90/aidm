"""DES-018.2 technical acceptance T01–T05; synthetic facts only."""
from dataclasses import replace
from itertools import combinations

import pytest

from aidm.geometry import (
    MockSpatialProvider, SpatialEdge, SpatialError, SpatialErrorCode,
    SpatialNode, SpatialRelation, SpatialSnapshot,
)
from aidm.combat.fixtures import (
    canonical_spatial_three_vs_three, canonical_three_vs_three, variable_three_vs_four, two_by_two,
)


def node(name, kind="actor", x=0, frame="local", area="test"):
    return SpatialNode(name, kind, area, frame, x, 0, 0)


def scenario(blocked=False):
    nodes = (node("Ralt"), node("Sho", x=1), node("Orc1", x=2),
             node("Orc2", x=3), node("chest", "object"), node("origin", "area_origin"))
    values = {
        ("Ralt", "Orc1"): (20, True, True),
        ("Ralt", "Orc2"): (21, not blocked, False),
        ("Ralt", "origin"): (240, True, False),
        ("Sho", "origin"): (22.5, True, False),
        ("Orc1", "origin"): (22.5, True, False),
        ("Orc2", "origin"): (22.6, True, False),
    }
    edges = tuple(SpatialEdge(a.entity_id, b.entity_id,
                              *values.get((a.entity_id, b.entity_id), (10, True, False)))
                  for a, b in combinations(nodes, 2))
    return MockSpatialProvider(SpatialSnapshot(1, nodes, edges))


def error(code, operation):
    with pytest.raises(SpatialError) as caught:
        operation()
    assert caught.value.code == code


def test_t01_explicit_symmetric_facts_and_fixture_seam():
    g = scenario()
    assert g.get_relation("Ralt", "Orc1") == SpatialRelation(20, True, True, 1)
    assert g.get_relation("Orc1", "Ralt") == SpatialRelation(20, True, True, 1)
    assert g.snapshot().nodes[2].x_ft == 2  # NOT the authored distance
    assert len(g.snapshot().edges) == 15
    assert g.get_relation("chest", "Sho").distance_ft == 10
    for factory in (canonical_three_vs_three, variable_three_vs_four, two_by_two):
        bg = factory().encounter.battleground
        migrated = bg.spatial_provider()
        count = len(bg.initial_placements)
        assert len(migrated.snapshot().nodes) == count
        assert len(migrated.snapshot().edges) == count * (count - 1) // 2
        assert migrated.snapshot().provenance == "SYNTHETIC_LEGACY_COMBAT_FIXTURE"
        for e in migrated.snapshot().edges:
            assert e.melee_eligible is (bg.melee(e.entity_a, e.entity_b) is True)
    ground = canonical_spatial_three_vs_three().encounter.battleground
    a, b = ground.spatial_provider(), ground.spatial_provider()
    assert a is not b
    assert len(a.snapshot().nodes) == 8
    assert len(a.snapshot().edges) == 28
    assert a.get_relation("alho", "orc-01").distance_ft == 5
    assert all(e.has_line_of_sight for e in a.snapshot().edges)
    a.update_nodes((replace(a.snapshot().nodes[0], x_ft=99),), (), expected_version=1)
    assert b.get_relation("alho", "orc-01").graph_snapshot_version == 1
    with pytest.raises(ValueError):
        replace(ground, spatial_snapshot=SpatialSnapshot(1, (node("alien"),), ()))
    wrong = tuple(replace(n, area_id="foreign") for n in ground.spatial_snapshot.nodes)
    with pytest.raises(ValueError):
        replace(ground, spatial_snapshot=SpatialSnapshot(1, wrong, ()))


@pytest.mark.parametrize("count", (1, 2, 7, 12))
def test_arbitrary_roster(count):
    nodes = tuple(node(str(i), x=i) for i in range(count))
    edges = tuple(SpatialEdge(a.entity_id, b.entity_id, 42, True, False)
                  for a, b in combinations(nodes, 2))
    g = MockSpatialProvider(SpatialSnapshot(1, nodes, edges))
    assert len(g.snapshot().edges) == count * (count - 1) // 2
    if count > 1:
        assert g.get_relation("0", str(count - 1)).distance_ft == 42


@pytest.mark.parametrize("bad", (None, True, float("nan"), float("inf"), -float("inf"), "5", 10**1000))
def test_t02_invalid_coordinates_and_distance(bad):
    with pytest.raises(SpatialError):
        node("a", x=bad)
    with pytest.raises(SpatialError):
        SpatialEdge("a", "b", bad, True, False)


@pytest.mark.parametrize("bad", (None, 0, 1, "true"))
def test_invalid_los(bad):
    with pytest.raises(SpatialError):
        SpatialEdge("a", "b", 1, bad, False)


@pytest.mark.parametrize("a,b", (("", "b"), ("a", "a"), (None, "b")))
def test_invalid_edge_identity(a, b):
    with pytest.raises(SpatialError):
        SpatialEdge(a, b, 1, True, False)


def test_invalid_definitions():
    for invalid in (lambda: node(""), lambda: node("a", "wrong"),
                    lambda: node("a", frame=""), lambda: SpatialEdge("a", "b", -1, True, False, False),
                    lambda: SpatialSnapshot(0, (), ()),
                    lambda: SpatialSnapshot(True, (), ()),
                    lambda: SpatialSnapshot(1, [], ()),
                    lambda: SpatialSnapshot(1, (node("a"),), []),
                    lambda: SpatialSnapshot(1, ("a",), ()),
                    lambda: SpatialSnapshot(1, (), ("edge",)),
                    lambda: MockSpatialProvider(None),
                    lambda: SpatialSnapshot(1, (node("a"), node("a", x=4)), ()),
                    lambda: SpatialSnapshot(1, (node("a"), node("b")), (
                        SpatialEdge("a", "b", 2, True, False, False), SpatialEdge("b", "a", 3, False, False)))):
        error(SpatialErrorCode.INVALID, invalid)
    error(SpatialErrorCode.UNKNOWN_ENTITY, lambda: SpatialSnapshot(
        1, (node("a"),), (SpatialEdge("a", "b", 2, True, False, False),)))
    error(SpatialErrorCode.FRAME_MISMATCH, lambda: SpatialSnapshot(
        1, (node("a"), node("b", frame="other")), (SpatialEdge("a", "b", 2, True, False, False),)))


def test_unknown_and_explicit_false():
    g = scenario(blocked=True)
    assert g.get_relation("Ralt", "Orc2").has_line_of_sight is False
    error(SpatialErrorCode.UNKNOWN_ENTITY, lambda: g.get_relation("missing", "Sho"))
    error(SpatialErrorCode.UNKNOWN_ENTITY, lambda: g.get_relation([], "Sho"))
    error(SpatialErrorCode.UNKNOWN_RELATION, lambda: g.get_relation("Sho", "Sho"))
    sparse = MockSpatialProvider(SpatialSnapshot(1, (node("a"), node("b"),
                                                   node("c", frame="other")), ()))
    error(SpatialErrorCode.UNKNOWN_RELATION, lambda: sparse.get_relation("a", "b"))
    error(SpatialErrorCode.FRAME_MISMATCH, lambda: sparse.get_relation("a", "c"))


def test_t03_atomic_update_stale_invalidated_and_read_only():
    g = scenario()
    before = g.snapshot()
    ralt = replace(before.nodes[0], x_ft=30)
    new = g.update_nodes((ralt,), (SpatialEdge("Ralt", "Orc1", 4, False, True),),
                         expected_version=1)
    assert new.graph_snapshot_version == 2 and new.nodes[0].x_ft == 30
    assert g.get_relation("Ralt", "Orc1", expected_version=2) == SpatialRelation(4, False, True, 2)
    assert g.get_relation("Sho", "Orc1").distance_ft == 10
    error(SpatialErrorCode.UNKNOWN_RELATION, lambda: g.get_relation("Ralt", "Orc2"))
    error(SpatialErrorCode.STALE_VERSION, lambda: g.get_relation("Ralt", "Orc1", expected_version=1))
    error(SpatialErrorCode.STALE_VERSION, lambda: g.get_relation("Ralt", "Orc1", expected_version=True))
    error(SpatialErrorCode.STALE_VERSION, lambda: g.update_nodes((ralt,), (), expected_version=1))
    for bad in (lambda: g.update_nodes((), (), expected_version=2),
                lambda: g.update_nodes([ralt], (), expected_version=2),
                lambda: g.update_nodes((ralt,), [], expected_version=2),
                lambda: g.update_nodes((ralt, ralt), (), expected_version=2),
                lambda: g.update_nodes((replace(ralt, kind="object"),), (), expected_version=2),
                lambda: g.update_nodes((ralt,), (SpatialEdge("Sho", "Orc1", 5, True, False, False),), expected_version=2)):
        error(SpatialErrorCode.INVALID, bad)
        assert g.snapshot() is new
    error(SpatialErrorCode.UNKNOWN_ENTITY, lambda: g.update_nodes(
        (ralt,), (SpatialEdge("Ralt", "missing", 1, True, False, False),), expected_version=2))
    assert g.snapshot() is new
    assert before.graph_snapshot_version == 1 and before.nodes[0].x_ft == 0
    assert g.get_relation("Ralt", "Orc1").distance_ft == 4
    assert g.snapshot() is new


def test_t04_consumer_owns_range_and_visibility():
    g = scenario()
    def eligible(target, limit):
        fact = g.get_relation("Ralt", target)
        return fact.has_line_of_sight and fact.distance_ft <= limit
    assert eligible("Orc1", 20)
    assert not eligible("Orc1", 19.9)
    assert not eligible("Orc2", 20)
    g = scenario(blocked=True)
    assert not eligible("Orc2", 100)
    assert g.get_relation("Ralt", "Orc2").distance_ft == 21


def test_t05_area_origin_and_inclusive_boundaries():
    g = scenario()
    origin = node("temporary", "area_origin", x=100)
    new = g.update_nodes((origin,), (
        SpatialEdge("Ralt", "temporary", 240, True, False, False),
        SpatialEdge("Sho", "temporary", 22.5, True, False, False),
        SpatialEdge("Orc1", "temporary", 22.5, True, False, False),
        SpatialEdge("Orc2", "temporary", 22.6, True, False, False),
    ), expected_version=1)
    assert g.get_relation("Ralt", "temporary").distance_ft <= 240
    inside = [a for a in ("Sho", "Orc1", "Orc2")
              if g.get_relation("temporary", a).distance_ft <= 22.5]
    assert inside == ["Sho", "Orc1"]
    error(SpatialErrorCode.UNKNOWN_RELATION, lambda: g.get_relation("temporary", "chest"))
    g.update_nodes((replace(origin, x_ft=101),),
                   (SpatialEdge("Ralt", "temporary", 240.1, True, False, False),),
                   expected_version=new.graph_snapshot_version)
    assert g.get_relation("Ralt", "temporary").distance_ft > 240
    error(SpatialErrorCode.UNKNOWN_RELATION, lambda: g.get_relation("temporary", "Sho"))

@pytest.mark.parametrize("bad", (None, 0, 1, "true"))
def test_melee_requires_actual_boolean(bad):
    with pytest.raises(SpatialError):
        SpatialEdge("a", "b", 5, True, bad)


def test_independent_melee_fact_and_legacy_session_graph():
    g = scenario()
    assert g.get_relation("Ralt", "Orc1").melee_eligible is True
    assert g.get_relation("Ralt", "Orc2").melee_eligible is False
    assert g.get_relation("Ralt", "Orc2").has_line_of_sight is True
    assert g.get_relation("Ralt", "Orc1").distance_ft == 20
    from aidm.combat.state import MockEncounterState
    f = canonical_three_vs_three()
    state = MockEncounterState.start(f, session_id="graph", trusted_token=object())
    assert state.spatial_provider.get_relation("alho", "orc-01").melee_eligible is True
    assert state.spatial_provider.get_relation("alho", "evro").melee_eligible is False
