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

    def __post_init__(self) -> None:
        _require(_version(self.graph_snapshot_version), "Invalid snapshot version")
        _require(_label(self.provenance), "Snapshot provenance required")
        _require(isinstance(self.nodes, tuple) and all(isinstance(n, SpatialNode) for n in self.nodes),
                 "Immutable typed nodes required")
        _require(isinstance(self.edges, tuple) and all(isinstance(e, SpatialEdge) for e in self.edges),
                 "Immutable typed edges required")
        _indexes(self)


def _same_frame(a: SpatialNode, b: SpatialNode) -> bool:
    return (a.area_id, a.frame_id) == (b.area_id, b.frame_id)


def _indexes(snapshot: SpatialSnapshot):
    nodes = {n.entity_id: n for n in snapshot.nodes}
    _require(len(nodes) == len(snapshot.nodes), "Duplicate entity")
    edges = {}
    for edge in snapshot.edges:
        _require(edge.key not in edges, "Duplicate or contradictory edge")
        _require(edge.entity_a in nodes and edge.entity_b in nodes,
                 "Unknown edge endpoint", SpatialErrorCode.UNKNOWN_ENTITY)
        _require(_same_frame(nodes[edge.entity_a], nodes[edge.entity_b]),
                 "Incompatible frames", SpatialErrorCode.FRAME_MISMATCH)
        edges[edge.key] = edge
    return nodes, edges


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
                                        retained + edges, self._snapshot.provenance)
            next_index, next_edges = _indexes(candidate)
            self._snapshot, self._nodes, self._edges = candidate, next_index, next_edges
            return candidate
