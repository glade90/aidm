"""DES-018.8 — bounded computed facts, explicit synthetic opt-in only.

Geometry supplies ordered facts, not combat rules. Live DB-owned occupancy,
stature, reach and cover mapping must be verified before any live activation.
No coordinates are stored outside the existing SpatialSnapshot.
"""
from aidm.turn_trace import traced
from dataclasses import dataclass, replace
from itertools import permutations
from math import cos, dist, hypot, radians, sin
from aidm.geometry import (
    MockSpatialProvider, SpatialSnapshot, SpatialRelation, SpatialError, SpatialErrorCode,
    SpatialNode, _finite, _label, _require, _same_frame,
)

PROVENANCE = "SYNTHETIC_COMPUTED_TEST"
REVIEWED_PROVENANCE = "REVIEWED_DATABASE_COMPUTED"
CONTACT_FT = 1e-9


@dataclass(frozen=True, slots=True)
class ActorFootprint:
    """Pinned occupied full diameters, not inferred from race or anatomy.

    Short-character exception is a separately verified source property.
    All missing optional values mean unknown. The planar ellipse has an
    explicit authored major-axis angle, not a facing action.
    """
    actor_id: str
    source_ref: str
    d1_ft: float
    d2_ft: float
    orientation_degrees: float
    height_ft: float | None = None
    short_exception: bool | None = None

    def __post_init__(self):
        _require(_label(self.actor_id) and _label(self.source_ref), "Invalid footprint identity")
        _require(all(_finite(v) and v > 0 for v in (self.d1_ft, self.d2_ft))
                 and self.d1_ft >= self.d2_ft, "Invalid occupied diameters")
        _require(_finite(self.orientation_degrees) and 0 <= self.orientation_degrees < 360,
                 "Invalid footprint orientation")
        _require(self.height_ft is None or (_finite(self.height_ft) and self.height_ft > 0),
                 "Invalid verified stature")
        _require(self.short_exception is None or type(self.short_exception) is bool,
                 "Invalid obstruction exception")


@dataclass(frozen=True, slots=True)
class ObjectOptics:
    object_id: str
    source_ref: str
    opaque: bool | None

    def __post_init__(self):
        _require(_label(self.object_id) and _label(self.source_ref), "Invalid optical identity")
        _require(self.opaque is None or type(self.opaque) is bool, "Invalid opacity")


@dataclass(frozen=True, slots=True)
class ReachInput:
    attacker: str
    target: str
    reach_ft: float
    source_ref: str
    profile_ref: str
    context_ref: str
    graph_version: int

    def __post_init__(self):
        _pair(self.attacker, self.target)
        _require(_finite(self.reach_ft) and self.reach_ft >= 0, "Invalid reach")
        _require(all(_label(v) for v in (self.source_ref, self.profile_ref, self.context_ref)),
                 "Missing reach context")
        _require(type(self.graph_version) is int and self.graph_version >= 1,
                 "Invalid reach version")


@dataclass(frozen=True, slots=True)
class CoverInput:
    attacker: str
    target: str
    classification: str
    penalty: int | None
    source_ref: str
    profile_ref: str
    graph_version: int

    def __post_init__(self):
        _pair(self.attacker, self.target)
        _require(self.classification in ("NONE", "PARTIAL", "BLOCKED", "UNKNOWN"),
                 "Invalid cover classification")
        _require((self.classification == "NONE" and type(self.penalty) is int and self.penalty == 0)
                 or (self.classification == "PARTIAL" and (self.penalty is None or
                     (type(self.penalty) is int and -4 <= self.penalty < 0)))
                 or (self.classification in ("BLOCKED", "UNKNOWN") and self.penalty is None),
                 "Invalid source-mapped cover")
        _require(_label(self.source_ref) and _label(self.profile_ref), "Missing cover provenance")
        _require(type(self.graph_version) is int and self.graph_version >= 1,
                 "Invalid cover version")


def _pair(a, b):
    _require(_label(a) and _label(b) and a != b, "Invalid ordered pair")


@dataclass(frozen=True, slots=True)
class ComputedScene:
    """Explicit fixture bounds/completeness and pinned input records.

    Bounds are scene reference-point bounds, not a movement/clearance policy.
    No claim of live occupancy or clearance; computed mode is test-only.
    """
    lower: tuple[float, float, float]
    upper: tuple[float, float, float]
    complete: bool
    profile_ref: str
    reach_context_ref: str
    actors: tuple[ActorFootprint, ...] = ()
    optics: tuple[ObjectOptics, ...] = ()
    reach: tuple[ReachInput, ...] = ()
    cover: tuple[CoverInput, ...] = ()
    contact_melee: bool = False
    open_space_no_cover: bool = False
    reviewed_scene_ref: str | None = None
    # Trusted dynamic Combat state, never a model-supplied geometry input.
    nonblocking_actor_ids: frozenset[str] = frozenset()

    def __post_init__(self):
        _require(all(isinstance(v, tuple) and len(v) == 3 and all(_finite(x) for x in v)
                     for v in (self.lower, self.upper))
                 and all(a < b and _finite(b-a) for a,b in zip(self.lower,self.upper)),
                 "Invalid bounded frame")
        _require(type(self.complete) is bool and _label(self.profile_ref)
                 and _label(self.reach_context_ref), "Missing scene authority")
        _require(type(self.contact_melee) is bool and not (self.contact_melee and self.reach),
                 "Contact melee cannot mix with authored reach")
        _require(type(self.open_space_no_cover) is bool and (not self.open_space_no_cover or (
                 self.contact_melee and self.complete and not self.cover)),
                 "Explicit complete movement no-cover scene required")
        _require(self.reviewed_scene_ref is None or (_label(self.reviewed_scene_ref)
                 and self.complete and self.contact_melee), "Invalid reviewed movement scene receipt")
        _require(type(self.nonblocking_actor_ids) is frozenset and
                 self.nonblocking_actor_ids <= {a.actor_id for a in self.actors},
                 "Invalid nonblocking occupancy membership")
        for records, cls, key in (
                (self.actors, ActorFootprint, lambda r:r.actor_id),
                (self.optics, ObjectOptics, lambda r:r.object_id),
                (self.reach, ReachInput, lambda r:(r.attacker,r.target)),
                (self.cover, CoverInput, lambda r:(r.attacker,r.target))):
            _require(isinstance(records, tuple) and all(isinstance(r, cls) for r in records),
                     "Typed immutable geometry inputs required")
            _require(len({key(r) for r in records}) == len(records), "Duplicate geometry input")


@dataclass(frozen=True, slots=True)
class ComputedRelation:
    distance_ft: float
    has_line_of_sight: bool | None
    melee_eligible: bool | None
    cover_classification: str
    cover_penalty: int | None
    graph_snapshot_version: int
    reach_source_ref: str | None
    cover_source_ref: str | None
    provenance: str = PROVENANCE


@dataclass(frozen=True, slots=True)
class PublicComputedRelation:
    observer: str
    target: str
    distance_ft: float
    has_line_of_sight: bool | None


@dataclass(frozen=True, slots=True)
class ComputedPlayerView:
    graph_snapshot_version: int
    nodes: tuple
    objects: tuple
    relations: tuple[PublicComputedRelation, ...]


def _point(node):
    return node.x_ft, node.y_ft, node.z_ft


def _box_contact(a, b, center, dims):
    """Closed segment/axis-aligned box, centered at authored reference point.
    None = invalid endpoint occupancy or numerically unavailable geometry.
    """
    low = tuple(c-d/2 for c,d in zip(center,dims))
    high = tuple(c+d/2 for c,d in zip(center,dims))
    if not all(_finite(v) for v in low+high):
        return None
    if any(all(lo < x < hi for x,lo,hi in zip(p,low,high)) for p in (a,b)):
        return None
    enter, leave = 0.0, 1.0
    for x,y,lo,hi in zip(a,b,low,high):
        delta = y-x
        lo -= CONTACT_FT
        hi += CONTACT_FT
        if delta == 0:
            if not lo <= x <= hi:
                return False
            continue
        t1,t2 = sorted(((lo-x)/delta,(hi-x)/delta))
        enter,leave = max(enter,t1),min(leave,t2)
        if enter > leave:
            return False
    return True


def _ellipse_contact(a, b, center, shape):
    """Closed planar segment versus explicitly oriented ellipse.
    Tolerance only for geometric contact, not attack range/reach.
    """
    angle = radians(shape.orientation_degrees)
    c,s = cos(angle),sin(angle)
    rx,ry = shape.d1_ft/2+CONTACT_FT,shape.d2_ft/2+CONTACT_FT
    def local(p):
        x,y = p[0]-center[0],p[1]-center[1]
        return (c*x+s*y)/rx,(-s*x+c*y)/ry
    p,q = local(a),local(b)
    if not all(_finite(v) for v in p+q):
        return None
    if hypot(*p) < 1 or hypot(*q) < 1:
        return None
    dx,dy = q[0]-p[0],q[1]-p[1]
    length = hypot(dx,dy)
    if not _finite(length):
        return None
    if length == 0:
        return hypot(*p) <= 1
    ux,uy = dx/length,dy/length
    t = max(0.0,min(length,-p[0]*ux-p[1]*uy))
    return hypot(p[0]+t*ux,p[1]+t*uy) <= 1


class ComputedSpatialProvider(MockSpatialProvider):
    """Existing provider seam, ordered materialised facts and atomic refresh.

    No fake symmetric Boolean edges in the legacy snapshot. The computed
    index is derived once from that snapshot and immutable trusted inputs.
    """
    def __init__(self, snapshot: SpatialSnapshot, scene: ComputedScene):
        super().__init__(snapshot)
        self._scene = scene
        self._facts = self._build(snapshot,scene)
        self._approach_cache = {}

    @staticmethod
    def _build(snapshot,scene):
        _require(isinstance(scene, ComputedScene) and not snapshot.edges and (
                 (snapshot.provenance==PROVENANCE and scene.reviewed_scene_ref is None)
                 or (snapshot.provenance==REVIEWED_PROVENANCE and scene.reviewed_scene_ref is not None)),
                 "Explicit synthetic or reviewed computed scene required")
        nodes = {n.entity_id:n for n in snapshot.nodes}
        _require(len({(n.area_id,n.frame_id) for n in nodes.values()}) <= 1,
                 "Computed scene requires one frame", SpatialErrorCode.FRAME_MISMATCH)
        _require(all(all(lo <= v <= hi for lo,v,hi in zip(scene.lower,_point(n),scene.upper))
                     for n in nodes.values()), "Node outside authored bounds")
        actors = {r.actor_id:r for r in scene.actors}
        if snapshot.provenance==REVIEWED_PROVENANCE:
            _require(set(actors)=={n.entity_id for n in snapshot.nodes if n.kind=="actor"}
                and all(a.height_ft is not None and type(a.short_exception) is bool for a in actors.values()),
                "Complete reviewed occupied dimensions and stature required")
        optics = {r.object_id:r for r in scene.optics}
        objects = {o.object_id:o for o in snapshot.objects}
        _require(not scene.open_space_no_cover or not any(n.kind=="object" for n in nodes.values()),
                 "No-cover fixture cannot contain objects")
        _require(all(k in nodes and nodes[k].kind=="actor" for k in actors)
                 and all(k in objects for k in optics), "Unbound geometry input")
        for r in scene.reach+scene.cover:
            _require(r.attacker in nodes and r.target in nodes
                     and nodes[r.attacker].kind=="actor" and nodes[r.target].kind=="actor"
                     and r.profile_ref==scene.profile_ref, "Unbound rule context")
            _require(r.graph_version==snapshot.graph_snapshot_version,
                     "Stale geometry rule input", SpatialErrorCode.STALE_VERSION)
        _require(all(r.context_ref==scene.reach_context_ref for r in scene.reach),
                 "Unsupported reach context")
        reaches = {(r.attacker,r.target):r for r in scene.reach}
        covers = {(r.attacker,r.target):r for r in scene.cover}
        los = ComputedSpatialProvider._sight_test(nodes,actors,objects,optics,scene)
        facts = {}
        for a,b in permutations(nodes.values(),2):
            distance = dist(_point(a),_point(b))
            _require(_finite(distance), "Nonfinite computed distance")
            clear = los(a,b)
            reach = reaches.get((a.entity_id,b.entity_id))
            adjacency = None if reach is None else distance<=reach.reach_ft
            if scene.contact_melee and a.entity_id in actors and b.entity_id in actors and a.z_ft==b.z_ft:
                from aidm.movement import footprint_gap, _axis_separated, _circle
                sa,sb=actors[a.entity_id],actors[b.entity_id]
                if not (_circle(sa) and _circle(sb)) and _axis_separated(_point(a),_point(b),sa,sb):
                    adjacency=False
                else:
                    gap=footprint_gap(_point(a),sa,_point(b),sb)
                    adjacency=None if gap is None or gap < -CONTACT_FT else abs(gap)<=CONTACT_FT
            if a.entity_id in scene.nonblocking_actor_ids or b.entity_id in scene.nonblocking_actor_ids:
                adjacency=False
            cover = covers.get((a.entity_id,b.entity_id))
            classification,penalty = ("UNKNOWN",None) if cover is None else (
                cover.classification,cover.penalty)
            if scene.open_space_no_cover and clear is True:
                classification,penalty = "NONE",0
            if clear is False:
                classification,penalty = "BLOCKED",None
            facts[(a.entity_id,b.entity_id)] = ComputedRelation(
                distance,clear,adjacency,
                classification,penalty,snapshot.graph_snapshot_version,
                reach.source_ref if reach else None,cover.source_ref if cover else (
                    (scene.reviewed_scene_ref or "SYNTHETIC_EXPLICIT_OPEN_SPACE") if scene.open_space_no_cover and clear is True else None),
                provenance=snapshot.provenance)
        return facts

    @staticmethod
    def _sight_test(nodes,actors,objects,optics,scene):
        """The one line-of-sight rule, for a pair of entities or an entity and a bare point."""
        def los(a,b):
            unknown = not scene.complete
            observer = actors.get(a.entity_id)
            for n in nodes.values():
                if n.entity_id in (a.entity_id,b.entity_id) or n.entity_id in scene.nonblocking_actor_ids or n.kind=="area_origin":
                    continue
                if n.kind=="object":
                    obj,opt = objects.get(n.entity_id),optics.get(n.entity_id)
                    opaque = opt.opaque if opt else None
                    if opaque is False:
                        continue
                    fp = obj.footprint if obj else None
                    if fp is None or fp.height_ft is None:
                        unknown = True
                        continue
                    contact = _box_contact(_point(a),_point(b),_point(n),
                                           (fp.width_ft,fp.depth_ft,fp.height_ft))
                    if contact is True and opaque is True:
                        return False
                    if contact is None or (contact and opaque is None):
                        unknown = True
                elif n.kind=="actor":
                    shape = actors.get(n.entity_id)
                    if shape is None:
                        unknown = True
                        continue
                    contact = _ellipse_contact(_point(a),_point(b),_point(n),shape)
                    if contact is False:
                        continue
                    if contact is None or not (a.z_ft==b.z_ft==n.z_ft):
                        unknown = True
                        continue
                    if shape.short_exception is False:
                        return False
                    if shape.short_exception is None or observer is None or (
                            observer.height_ft is None or shape.height_ft is None):
                        unknown = True
                    elif observer.height_ft <= shape.height_ft:
                        return False
                    # Known taller observer sees over this explicitly approved
                    # short blocker; no species or character-name branch.
            return None if unknown else True
        return los

    def refresh_nonblocking(self, actor_ids, *, expected_version):
        """Host-only occupancy refresh; preserve node positions and provenance.

        The Combat rule resolver supplies the exact membership, not Geometry.
        Publish rebuilt edges and invalidate previews under the same lock.
        """
        with self._lock:
            self._check_version(expected_version)
            _require(self._scene.contact_melee and type(actor_ids) is frozenset and actor_ids <= {
                a.actor_id for a in self._scene.actors},"Invalid nonblocking actor set")
            if actor_ids==self._scene.nonblocking_actor_ids:
                return self._snapshot
            scene=replace(self._scene,nonblocking_actor_ids=actor_ids,cover=(),reach=())
            snapshot=replace(self._snapshot,graph_snapshot_version=expected_version+1)
            # No resurrection capability is implemented. Do not revive a
            # footprint implicitly under a living combatant or solid object.
            _require(self._scene.nonblocking_actor_ids <= actor_ids,"Resurrection requires reviewed placement")
            return self.replace_scene(snapshot,scene,expected_version=expected_version)

    def matches_profile(self,profile_ref):
        with self._lock:
            return profile_ref==self._scene.profile_ref

    def get_facts(self,a,b,*,expected_version=None):
        with self._lock:
            if expected_version is not None:
                self._check_version(expected_version)
            _require(_label(a) and _label(b) and a in self._nodes and b in self._nodes,
                     "Unknown spatial entity",SpatialErrorCode.UNKNOWN_ENTITY)
            _require(a!=b,"Missing ordered relation",SpatialErrorCode.UNKNOWN_RELATION)
            return self._facts[(a,b)]

    def _place(self,where):
        """An entity's current point, or a bare point inside the reviewed bounds (DES-006.3)."""
        if isinstance(where,str):
            _require(where in self._nodes,"Unknown spatial entity",SpatialErrorCode.UNKNOWN_ENTITY)
            return self._nodes[where]
        _require(isinstance(where,tuple) and len(where)==3 and all(_finite(v) for v in where)
                 and all(lo<=v<=hi for lo,v,hi in zip(self._scene.lower,where,self._scene.upper)),
                 "Point outside authored bounds")
        frame=next(iter(self._nodes.values()))
        return SpatialNode("effect-point","area_origin",frame.area_id,frame.frame_id,*(float(v) for v in where))

    def point_facts(self,observer,where,*,expected_version=None):
        """(distance in feet, line of sight or None if unknown) from an entity to a bare point. Reads only."""
        with self._lock:
            if expected_version is not None:
                self._check_version(expected_version)
            a,b=self._place(observer),self._place(where)
            shapes={r.actor_id:r for r in self._scene.actors}
            # Whoever stands on the point does not hide it, just as a target never hides itself.
            nodes={k:n for k,n in self._nodes.items() if k==observer or k not in shapes
                   or dist(_point(n),_point(b))>max(shapes[k].d1_ft,shapes[k].d2_ft)/2}
            los=self._sight_test(nodes,shapes,
                {o.object_id:o for o in self._snapshot.objects},{r.object_id:r for r in self._scene.optics},self._scene)
            return dist(_point(a),_point(b)),los(a,b)

    def within(self,where,radius_ft,*,expected_version=None):
        """Combatants whose reference point lies within the radius (inclusive), nearest first. Reads only.

        Distance alone: whether something reaches them through an obstruction is a rule question, not geometry.
        """
        with self._lock:
            if expected_version is not None:
                self._check_version(expected_version)
            _require(_finite(radius_ft) and radius_ft>0,"Invalid area radius")
            centre=_point(self._place(where))
            found=((dist(centre,_point(n)),n.entity_id) for n in self._nodes.values() if n.kind=="actor")
            return tuple(ident for d,ident in sorted(found) if d<=radius_ft+1e-9)

    def get_relation(self,a,b,*,expected_version=None):
        f = self.get_facts(a,b,expected_version=expected_version)
        _require(f.has_line_of_sight is not None and f.melee_eligible is not None,
                 "Incomplete computed relation",SpatialErrorCode.UNKNOWN_RELATION)
        return SpatialRelation(f.distance_ft,f.has_line_of_sight,f.melee_eligible,
                               f.graph_snapshot_version)

    def replace_scene(self,snapshot,scene,*,expected_version):
        """Trusted authored fixture replacement, not live movement execution.

        Require fresh versioned inputs, then publish one full coherent index.
        No retained stale third-party cover/reach/LOS.
        """
        with self._lock:
            self._check_version(expected_version)
            _require(isinstance(snapshot,SpatialSnapshot) and
                     snapshot.graph_snapshot_version==expected_version+1,
                     "Invalid next snapshot",SpatialErrorCode.STALE_VERSION)
            _require({n.entity_id:n.kind for n in snapshot.nodes}==
                     {n.entity_id:n.kind for n in self._snapshot.nodes},
                     "Computed fixture refresh requires same entities")
            _require({(n.area_id,n.frame_id) for n in snapshot.nodes}==
                     {(n.area_id,n.frame_id) for n in self._snapshot.nodes},
                     "Computed fixture refresh requires same frame")
            _require(isinstance(scene,ComputedScene) and scene.profile_ref==self._scene.profile_ref
                     and scene.reach_context_ref==self._scene.reach_context_ref
                     and scene.reviewed_scene_ref==self._scene.reviewed_scene_ref
                     and snapshot.provenance==self._snapshot.provenance
                     and scene.contact_melee==self._scene.contact_melee,
                     "Computed fixture refresh requires same rule context")
            if snapshot.provenance==REVIEWED_PROVENANCE:
                _require((scene.actors,scene.lower,scene.upper,scene.optics,scene.open_space_no_cover,
                          snapshot.objects)==(self._scene.actors,self._scene.lower,self._scene.upper,
                          self._scene.optics,self._scene.open_space_no_cover,self._snapshot.objects),
                         "Reviewed occupied facts and scene review are immutable during combat")
            # Build and validate before any mutation, under the same lock.
            candidate = self._build(snapshot,scene)
            self._snapshot,self._nodes,self._edges,self._scene,self._facts = (
                snapshot,{n.entity_id:n for n in snapshot.nodes},{},scene,candidate)
            self._approach_cache.clear()
            return snapshot

    def _check_reviewed_grants(self, allowances):
        if self._snapshot.provenance==REVIEWED_PROVENANCE:
            from aidm.movement import MovementAllowance
            _require(isinstance(allowances,tuple) and bool(allowances)
                     and all(isinstance(a,MovementAllowance) and a.state_version is not None
                             for a in allowances)
                     and len({a.state_version for a in allowances})==1,
                     "Reviewed movement requires one Combat state-version authority")

    def preview_approach(self, actor_id, target_id, allowances, *, expected_version, round_index):
        """Read-only straight approach within budget; same swept contact solver.
        Returned destination is a candidate, not permission to move or attack.
        """
        from aidm.movement import MoveIntent, resolve_moves
        from math import hypot
        with self._lock:
            self._check_version(expected_version)
            _require(self._scene.contact_melee, "Explicit movement fixture required")
            self._check_reviewed_grants(allowances)
            _require(actor_id!=target_id and actor_id in self._nodes and target_id in self._nodes
                     and self._nodes[actor_id].kind==self._nodes[target_id].kind=="actor"
                     and actor_id not in self._scene.nonblocking_actor_ids
                     and target_id not in self._scene.nonblocking_actor_ids,
                     "Unknown approach actors")
            grant=next((g for g in allowances if g.actor_id==actor_id),None)
            _require(grant is not None, "Missing current movement authority")
            p,q=_point(self._nodes[actor_id]),_point(self._nodes[target_id])
            distance=hypot(q[0]-p[0],q[1]-p[1])
            _require(distance>0 and p[2]==q[2], "Unsupported approach")
            ratio=min(1.0,grant.feet/distance)
            # Round toward origin if floating-point multiplication would
            # exceed the allowance by a machine rounding unit.
            from math import nextafter, pi
            from aidm.movement import _support
            shape=next(a for a in self._scene.actors if a.actor_id==actor_id)
            for axis in (0,1):
                delta=q[axis]-p[axis]
                if delta==0: continue
                extent=_support(shape,axis*pi/2)
                limit=(self._scene.upper[axis]-extent if delta>0 else self._scene.lower[axis]+extent)
                ratio=min(ratio,max(0.0,(limit-p[axis])/delta))
            dest=(p[0]+(q[0]-p[0])*ratio,p[1]+(q[1]-p[1])*ratio,p[2])
            for _ in range(8):
                if hypot(dest[0]-p[0],dest[1]-p[1])<=grant.feet:
                    break
                dest=(nextafter(dest[0],p[0]),nextafter(dest[1],p[1]),p[2])
            _,receipts=resolve_moves(self._snapshot,self._scene,
                (MoveIntent(actor_id,dest),),allowances,round_index)
            return receipts[0]

    @traced("actor_id","target_id","allowances","expected_version","round_index")
    def best_approach(self, actor_id, target_id, allowances, *, expected_version, round_index):
        with self._lock:
            self._check_version(expected_version)
            self._check_reviewed_grants(allowances)
            key=(actor_id,target_id,allowances,expected_version,round_index)
            if key not in self._approach_cache:
                self._approach_cache[key]=self._search_approach(actor_id,target_id,allowances,
                    expected_version=expected_version,round_index=round_index)
            return self._approach_cache[key]

    def _search_approach(self, actor_id, target_id, allowances, *, expected_version, round_index):
        """Bounded approach search with swept, budgeted turns.

        Test the direct path first, then
        sampled bearings around obstacles using the same continuous swept
        footprint solver. Rank by remaining target gap, then travel cost;
        never offer movement away from an already adjacent target.
        """
        from aidm.movement import MoveIntent, resolve_moves, footprint_gap, _support
        from math import atan2, cos, sin, pi, hypot, nextafter
        with self._lock:
            self._check_version(expected_version)
            direct=self.preview_approach(actor_id,target_id,allowances,
                expected_version=expected_version,round_index=round_index)
            p,q=_point(self._nodes[actor_id]),_point(self._nodes[target_id])
            shapes={a.actor_id:a for a in self._scene.actors}
            sa,sb=shapes[actor_id],shapes[target_id]
            initial=footprint_gap(p,sa,q,sb)
            def gap(receipt):
                return footprint_gap(receipt.destination,sa,q,sb)
            if initial<=CONTACT_FT or gap(direct)<=CONTACT_FT:
                return direct
            grant=next(g for g in allowances if g.actor_id==actor_id)
            if grant.feet<=0:
                return direct
            # If the unobstructed direct path uses its entire allowance,
            # no other segment can reduce centre separation more for circles.
            if (sa.d1_ft==sa.d2_ft and sb.d1_ft==sb.d2_ft
                    and not direct.stopped_at_contact and
                    direct.actual_feet>=grant.feet-CONTACT_FT):
                return direct
            bearing=atan2(q[1]-p[1],q[0]-p[0])
            best=direct
            best_score=(max(0.0,gap(direct)),direct.actual_feet)
            # Geometry-derived bearings, not encounter coordinates. Limit
            # work independent of roster size; each segment is validated.
            for step in (1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8,-8):
                angle=bearing+step*pi/16
                dx,dy=cos(angle),sin(angle)
                length=grant.feet
                for axis,direction in enumerate((dx,dy)):
                    if direction==0: continue
                    extent=_support(sa,axis*pi/2)
                    limit=(self._scene.upper[axis]-extent if direction>0
                           else self._scene.lower[axis]+extent)
                    length=min(length,(limit-p[axis])/direction)
                if length<=CONTACT_FT: continue
                # Choose a point on the ray nearest the target, capped at
                # allowance and full-footprint bounds.
                length=min(length,max(0.0,(q[0]-p[0])*dx+(q[1]-p[1])*dy))
                if length<=CONTACT_FT: continue
                length=nextafter(length,0.0)
                dest=(p[0]+dx*length,p[1]+dy*length,p[2])
                for _ in range(8):
                    if hypot(dest[0]-p[0],dest[1]-p[1])<=grant.feet: break
                    dest=(nextafter(dest[0],p[0]),nextafter(dest[1],p[1]),p[2])
                try:
                    _,receipts=resolve_moves(self._snapshot,self._scene,
                        (MoveIntent(actor_id,dest),),allowances,round_index)
                except SpatialError:
                    continue
                candidate=receipts[0]
                residual=gap(candidate)
                if residual is None or residual>initial-CONTACT_FT: continue
                score=(max(0.0,residual),candidate.actual_feet)
                if score[0]<best_score[0]-CONTACT_FT or (
                        abs(score[0]-best_score[0])<=CONTACT_FT and score[1]<best_score[1]):
                    best,best_score=candidate,score
                if best_score[0]<=CONTACT_FT:
                    break
            if best_score[0] > CONTACT_FT and direct.stopped_at_contact:
                from aidm.approach import detour
                best = detour(self._snapshot, self._scene, actor_id, target_id,
                              allowances, round_index, best)
            return best

    @traced("intent","allowances","expected_version","round_index")
    def preview_move(self, intent, allowances, *, expected_version, round_index):
        """Read-only validation; no geometry/state writes."""
        from aidm.movement import resolve_moves
        with self._lock:
            self._check_version(expected_version)
            _require(self._scene.contact_melee, "Explicit movement fixture required")
            self._check_reviewed_grants(allowances)
            return resolve_moves(self._snapshot,self._scene,(intent,),allowances,round_index)[1][0]

    @traced("intents","allowances","expected_version","round_index")
    def preview_batch(self, intents, allowances, *, expected_version, round_index):
        """Validate simultaneous paths without publishing the graph."""
        from aidm.movement import resolve_moves
        with self._lock:
            self._check_version(expected_version)
            _require(self._scene.contact_melee, "Explicit movement fixture required")
            self._check_reviewed_grants(allowances)
            snapshot, receipts = resolve_moves(self._snapshot,self._scene,intents,allowances,round_index)
            scene = replace(self._scene,cover=(),reach=())
            return receipts, self._build(snapshot,scene)

    @traced("intents","allowances","expected_version","round_index")
    def move_batch(self, intents, allowances, *, expected_version, round_index):
        """Trusted fixture-only movement transaction under existing graph lock."""
        from aidm.movement import resolve_moves
        with self._lock:
            self._check_version(expected_version)
            _require(self._scene.contact_melee, "Explicit movement fixture required")
            self._check_reviewed_grants(allowances)
            snapshot, receipts = resolve_moves(self._snapshot,self._scene,intents,allowances,round_index)
            if snapshot is not self._snapshot:
                scene = replace(self._scene,cover=(),reach=())
                self.replace_scene(snapshot,scene,expected_version=expected_version)
            return receipts

    def update_nodes(self,nodes,edges,*,expected_version):
        _require(False,"Computed mode requires full authored scene refresh")

    def player_safe_computed_scene(self,*,visible_entity_ids,
                                   visible_relation_keys=frozenset(),expected_version=None):
        with self._lock:
            base = super().player_safe_scene(visible_entity_ids=visible_entity_ids,
                                              expected_version=expected_version)
            _require(isinstance(visible_relation_keys,frozenset) and all(
                isinstance(k,tuple) and len(k)==2 and all(_label(v) for v in k) and k[0]!=k[1]
                for k in visible_relation_keys),"Invalid ordered relation scope")
            admitted = {n.entity_id for n in base.nodes}
            relations = tuple(PublicComputedRelation(a,b,f.distance_ft,f.has_line_of_sight)
                              for (a,b),f in self._facts.items()
                              if (a,b) in visible_relation_keys and a in admitted and b in admitted)
            return ComputedPlayerView(base.graph_snapshot_version,base.nodes,base.objects,relations)
