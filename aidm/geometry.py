"""DES-018.2: deterministic authored spatial facts, not a geometry calculator.

Trusted internal service only. Combat owns eligibility and range comparisons.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from threading import RLock
from typing import Protocol


class SpatialErrorCode(str, Enum):
    INVALID = "INVALID"
    UNKNOWN_ENTITY = "UNKNOWN_ENTITY"
    UNKNOWN_RELATION = "UNKNOWN_RELATION"
    FRAME_MISMATCH = "FRAME_MISMATCH"
    STALE_VERSION = "STALE_VERSION"


class SpatialError(ValueError):
    def __init__(self, code: SpatialErrorCode, message: str):
        self.code = code
        super().__init__(message)


def _require(condition: bool, message: str,
             code: SpatialErrorCode = SpatialErrorCode.INVALID) -> None:
    if not condition:
        raise SpatialError(code, message)


def _label(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _finite(value: object) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _version(value: object) -> bool:
    return type(value) is int and value >= 1


@dataclass(frozen=True, slots=True)
class ObjectFootprint:
    """Authored full horizontal box dimensions in feet; height may be unknown.

    Not a collision algorithm or an assumption about an object's orientation.
    """
    width_ft: float
    depth_ft: float
    height_ft: float | None = None

    def __post_init__(self) -> None:
        _require(all(_finite(v) and v > 0 for v in (self.width_ft, self.depth_ft)),
                 "Invalid object footprint")
        _require(self.height_ft is None or
                 (_finite(self.height_ft) and self.height_ft > 0),
                 "Invalid object height")


@dataclass(frozen=True, slots=True)
class ObjectEffect:
    """Generic trusted effect reference; no effect execution or expiry scheduler."""
    instance_id: str
    effect_ref: str
    source_ref: str
    expires_at_game_seconds: int | None = None

    def __post_init__(self) -> None:
        _require(all(_label(v) for v in
                     (self.instance_id, self.effect_ref, self.source_ref)),
                 "Invalid object effect identity")
        _require(self.expires_at_game_seconds is None or
                 (type(self.expires_at_game_seconds) is int and
                  self.expires_at_game_seconds >= 0), "Invalid object effect expiry")


@dataclass(frozen=True, slots=True)
class InanimateDungeonObject:
    """Instance metadata: placement is the SpatialNode with the same ID.

    Immutable authored properties; a trusted fixture can replace one instance.
    Future typed interactions may extend this class, never generic door logic.
    None means unknown. A visible description is separately authored, not a
    serialization of private physical attributes, effects or discovery facts.
    """
    object_id: str
    object_kind: str
    definition_ref: str
    source_ref: str
    publicly_visible: bool = False
    player_description: str | None = None
    material: str | None = None
    physical_condition: str | None = None
    appearance: str | None = None
    sensory_description: str | None = None
    footprint: ObjectFootprint | None = None
    solid: bool | None = None
    cover_candidate: bool | None = None
    knowledge_ref: str | None = None
    hidden_traits: tuple[str, ...] = ()
    effects: tuple[ObjectEffect, ...] = ()
    interaction_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require(all(_label(v) for v in (self.object_id, self.object_kind,
                     self.definition_ref, self.source_ref)), "Invalid object identity")
        _require(type(self.publicly_visible) is bool, "Explicit object visibility required")
        _require(all(v is None or _label(v) for v in (
            self.player_description, self.material, self.physical_condition,
            self.appearance, self.sensory_description, self.knowledge_ref)),
            "Invalid object description")
        _require(self.footprint is None or isinstance(self.footprint, ObjectFootprint),
                 "Invalid object footprint reference")
        _require(all(v is None or type(v) is bool for v in (self.solid, self.cover_candidate)),
                 "Invalid optional object physical fact")
        _require(all(isinstance(values, tuple) and all(_label(v) for v in values)
                     and len(set(values)) == len(values)
                     for values in (self.hidden_traits, self.interaction_refs)),
                 "Invalid object reference collection")
        _require(isinstance(self.effects, tuple) and
                 all(isinstance(e, ObjectEffect) for e in self.effects),
                 "Typed immutable object effects required")
        _require(len({e.instance_id for e in self.effects}) == len(self.effects),
                 "Duplicate object effect")


@dataclass(frozen=True, slots=True)
class SpatialNode:
    entity_id: str
    kind: str
    area_id: str
    frame_id: str
    x_ft: float
    y_ft: float
    z_ft: float

    def __post_init__(self) -> None:
        _require(all(_label(v) for v in
                     (self.entity_id, self.area_id, self.frame_id)), "Invalid node identity/frame")
        _require(self.kind in ("actor", "object", "area_origin"), "Invalid node kind")
        _require(all(_finite(v) for v in (self.x_ft, self.y_ft, self.z_ft)),
                 "Coordinates must be finite numbers")


@dataclass(frozen=True, slots=True)
class SpatialEdge:
    entity_a: str
    entity_b: str
    distance_ft: float
    has_line_of_sight: bool
    melee_eligible: bool

    def __post_init__(self) -> None:
        _require(_label(self.entity_a) and _label(self.entity_b)
                 and self.entity_a != self.entity_b, "Invalid edge endpoints")
        _require(_finite(self.distance_ft) and self.distance_ft >= 0,
                 "Distance must be finite and nonnegative")
        _require(type(self.has_line_of_sight) is bool, "Explicit Boolean LOS required")
        _require(type(self.melee_eligible) is bool, "Explicit Boolean melee eligibility required")

    @property
    def key(self) -> tuple[str, str]:
        return tuple(sorted((self.entity_a, self.entity_b)))


@dataclass(frozen=True, slots=True)
class SpatialRelation:
    distance_ft: float
    has_line_of_sight: bool
    melee_eligible: bool
    graph_snapshot_version: int


@dataclass(frozen=True, slots=True)
class SpatialSnapshot:
    graph_snapshot_version: int
    nodes: tuple[SpatialNode, ...]
    edges: tuple[SpatialEdge, ...]
    provenance: str = "AUTHORED_TEST"
    objects: tuple[InanimateDungeonObject, ...] = ()

    def __post_init__(self) -> None:
        _require(_version(self.graph_snapshot_version), "Invalid snapshot version")
        _require(_label(self.provenance), "Snapshot provenance required")
        _require(isinstance(self.nodes, tuple) and all(isinstance(n, SpatialNode) for n in self.nodes),
                 "Immutable typed nodes required")
        _require(isinstance(self.edges, tuple) and all(isinstance(e, SpatialEdge) for e in self.edges),
                 "Immutable typed edges required")
        _require(isinstance(self.objects, tuple) and
                 all(isinstance(obj, InanimateDungeonObject) for obj in self.objects),
                 "Typed immutable object records required")
        _indexes(self)


def _same_frame(a: SpatialNode, b: SpatialNode) -> bool:
    return (a.area_id, a.frame_id) == (b.area_id, b.frame_id)


def _indexes(snapshot: SpatialSnapshot):
    nodes = {n.entity_id: n for n in snapshot.nodes}
    _require(len(nodes) == len(snapshot.nodes), "Duplicate entity")
    object_ids = {obj.object_id for obj in snapshot.objects}
    _require(len(object_ids) == len(snapshot.objects), "Duplicate object instance")
    _require(all(ident in nodes and nodes[ident].kind == "object" for ident in object_ids),
             "Object metadata must bind to an object node")
    edges = {}
    for edge in snapshot.edges:
        _require(edge.key not in edges, "Duplicate or contradictory edge")
        _require(edge.entity_a in nodes and edge.entity_b in nodes,
                 "Unknown edge endpoint", SpatialErrorCode.UNKNOWN_ENTITY)
        _require(_same_frame(nodes[edge.entity_a], nodes[edge.entity_b]),
                 "Incompatible frames", SpatialErrorCode.FRAME_MISMATCH)
        edges[edge.key] = edge
    return nodes, edges


@dataclass(frozen=True, slots=True)
class PlayerObjectView:
    object_id: str
    description: str | None


@dataclass(frozen=True, slots=True)
class PlayerSpatialView:
    """Scoped read-only projection, not a private snapshot or a geometry oracle."""
    graph_snapshot_version: int
    nodes: tuple[SpatialNode, ...]
    edges: tuple[SpatialEdge, ...]
    objects: tuple[PlayerObjectView, ...]


class SpatialProvider(Protocol):
    """Consumer-facing seam; a future real Geometry service can implement it."""

    def get_relation(self, a: str, b: str, *,
                     expected_version: int | None = None) -> SpatialRelation: ...


class MockSpatialProvider:
    """Isolated in-memory authored snapshots; no coordinate-derived facts."""

    def __init__(self, snapshot: SpatialSnapshot):
        _require(isinstance(snapshot, SpatialSnapshot), "Typed snapshot required")
        self._lock = RLock()
        self._snapshot = snapshot
        self._nodes, self._edges = _indexes(snapshot)

    def snapshot(self) -> SpatialSnapshot:
        with self._lock:
            return self._snapshot

    def player_safe_scene(self, *, visible_entity_ids: frozenset[str],
                          visible_relation_keys: frozenset[tuple[str, str]] = frozenset(),
                          expected_version: int | None = None) -> PlayerSpatialView:
        """Trusted caller supplies permitted identities and independently safe edges.

        Bare legacy object nodes have no visibility metadata and are omitted.
        Even an allowlisted hidden object is omitted until trusted discovery.
        Edges default to none: endpoint visibility alone cannot authorise a
        relation whose facts might disclose a hidden obstacle.
        """
        with self._lock:
            if expected_version is not None:
                self._check_version(expected_version)
            _require(isinstance(visible_entity_ids, frozenset) and
                     all(_label(v) for v in visible_entity_ids),
                     "Invalid scene visibility scope")
            _require(isinstance(visible_relation_keys, frozenset) and
                     all(isinstance(key, tuple) and len(key) == 2 and
                         all(_label(v) for v in key) and key[0] < key[1]
                         for key in visible_relation_keys),
                     "Invalid scene relation scope")
            public_objects = tuple(obj for obj in self._snapshot.objects
                                   if obj.publicly_visible and obj.object_id in visible_entity_ids)
            public_object_ids = {obj.object_id for obj in public_objects}
            nodes = tuple(node for node in self._snapshot.nodes
                          if node.entity_id in visible_entity_ids and
                          (node.kind != "object" or node.entity_id in public_object_ids))
            admitted = {node.entity_id for node in nodes}
            edges = tuple(edge for edge in self._snapshot.edges
                          if edge.key in visible_relation_keys and
                          edge.entity_a in admitted and edge.entity_b in admitted)
            return PlayerSpatialView(
                self._snapshot.graph_snapshot_version, nodes, edges,
                tuple(PlayerObjectView(obj.object_id, obj.player_description)
                      for obj in public_objects))

    def _check_version(self, expected: int) -> None:
        _require(_version(expected) and expected == self._snapshot.graph_snapshot_version,
                 "Stale or invalid spatial version", SpatialErrorCode.STALE_VERSION)

    def get_relation(self, a: str, b: str, *,
                     expected_version: int | None = None) -> SpatialRelation:
        with self._lock:
            if expected_version is not None:
                self._check_version(expected_version)
            _require(_label(a) and _label(b) and a in self._nodes and b in self._nodes,
                     "Unknown spatial entity", SpatialErrorCode.UNKNOWN_ENTITY)
            _require(_same_frame(self._nodes[a], self._nodes[b]),
                     "Incompatible frames", SpatialErrorCode.FRAME_MISMATCH)
            edge = self._edges.get(tuple(sorted((a, b))))
            _require(edge is not None, "Missing authored relation", SpatialErrorCode.UNKNOWN_RELATION)
            return SpatialRelation(edge.distance_ft, edge.has_line_of_sight, edge.melee_eligible,
                                   self._snapshot.graph_snapshot_version)

    def update_nodes(self, nodes: tuple[SpatialNode, ...], edges: tuple[SpatialEdge, ...],
                     *, expected_version: int) -> SpatialSnapshot:
        """Replace/add authored nodes; invalidate every incident edge not resupplied.

        Only incident edges may be supplied here. Unaffected facts persist.
        Validation completes before publishing the new coherent version.
        """
        with self._lock:
            self._check_version(expected_version)
            _require(isinstance(nodes, tuple) and bool(nodes)
                     and all(isinstance(n, SpatialNode) for n in nodes), "Typed changed nodes required")
            _require(isinstance(edges, tuple) and all(isinstance(e, SpatialEdge) for e in edges),
                     "Typed replacement edges required")
            changes = {n.entity_id: n for n in nodes}
            _require(len(changes) == len(nodes), "Duplicate changed entity")
            _require(all(n.entity_id not in self._nodes or
                         self._nodes[n.entity_id].kind == n.kind for n in nodes),
                     "Cannot change entity kind")
            _require(all(e.entity_a in changes or e.entity_b in changes for e in edges),
                     "Replacement edge must be incident to changed node")
            next_nodes = dict(self._nodes)
            next_nodes.update(changes)
            retained = tuple(e for e in self._edges.values()
                             if e.entity_a not in changes and e.entity_b not in changes)
            candidate = SpatialSnapshot(expected_version + 1, tuple(next_nodes.values()),
                                        retained + edges, self._snapshot.provenance,
                                        self._snapshot.objects)
            next_index, next_edges = _indexes(candidate)
            self._snapshot, self._nodes, self._edges = candidate, next_index, next_edges
            return candidate
