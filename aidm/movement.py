"""DES-018.7 fixture-only planar movement using existing spatial authority.

Geometry accepts explicit trusted per-round allowances, not encumbrance guesses.
A batch represents simultaneous paths with constant speed over a common phase.
A single path uses the same solver against stationary occupancy. Contact stops
all involved moving actors; recompute subsequent contacts after each stop.
Noncircular swept collision is intentionally fail-closed pending its oracle.
"""
from dataclasses import dataclass, replace
from math import hypot, sqrt, radians, cos, sin, pi
from aidm.geometry import _require, _finite, _label
from aidm.computed_geometry import CONTACT_FT, _point

@dataclass(frozen=True, slots=True)
class MovementAllowance:
    actor_id: str
    round_index: int
    feet: float
    source_ref: str
    profile_ref: str

    def __post_init__(self):
        _require(all(_label(v) for v in (self.actor_id,self.source_ref,self.profile_ref))
                 and type(self.round_index) is int and self.round_index >= 1
                 and _finite(self.feet) and self.feet >= 0, "Invalid authorised allowance")

@dataclass(frozen=True, slots=True)
class MoveIntent:
    actor_id: str
    destination: tuple[float,float,float]
    maneuver: str = "NORMAL"

    def __post_init__(self):
        _require(_label(self.actor_id) and isinstance(self.destination,tuple)
                 and len(self.destination)==3 and all(_finite(x) for x in self.destination)
                 and self.maneuver in ("NORMAL","FIGHTING_WITHDRAWAL","RETREAT"),
                 "Invalid movement intent")

@dataclass(frozen=True, slots=True)
class MoveReceipt:
    actor_id: str
    origin: tuple
    destination: tuple
    actual_feet: float
    maneuver: str
    stopped_at_contact: bool

def footprint_gap(a,sa,b,sb):
    """Signed separating support gap for planar convex ellipses.

    Exact for circles. For ellipses maximise separating-axis support gap
    using bounded angular refinement. Near unresolved numerical contact
    return unknown rather than invent reach. Cardinal axes included exactly.
    """
    dx,dy=b[0]-a[0],b[1]-a[1]
    if sa.d1_ft==sa.d2_ft and sb.d1_ft==sb.d2_ft:
        return hypot(dx,dy)-(sa.d1_ft+sb.d1_ft)/2
    def support(s,t):
        u=t-radians(s.orientation_degrees)
        return hypot(s.d1_ft*cos(u),s.d2_ft*sin(u))/2
    def gap(t):
        return dx*cos(t)+dy*sin(t)-support(sa,t)-support(sb,t)
    n=128
    step=2*pi/n
    samples=[gap(i*step) for i in range(n)]
    maxima=[]
    for i,v in enumerate(samples):
        if v>=samples[i-1] and v>=samples[(i+1)%n]:
            lo,hi=(i-1)*step,(i+1)*step
            for _ in range(70):
                l=(2*lo+hi)/3; r=(lo+2*hi)/3
                if gap(l)<gap(r): lo=l
                else: hi=r
            maxima.append(max(v,gap((lo+hi)/2)))
    return max(maxima) if maxima else None

def _circle_contact(p,q,v,w,r,remaining):
    dx,dy=p[0]-q[0],p[1]-q[1]
    vx,vy=v[0]-w[0],v[1]-w[1]
    c=dx*dx+dy*dy-r*r
    dot=dx*vx+dy*vy
    speed=vx*vx+vy*vy
    if c<=CONTACT_FT*max(1,r):
        return 0.0 if dot<0 else None
    if speed==0 or dot>=0: return None
    disc=dot*dot-speed*c
    if disc<0: return None
    t=c/(-dot+sqrt(disc))
    return t if 0<=t<=remaining else None

def resolve_moves(snapshot,scene,intents,allowances,round_index):
    _require(scene.complete and type(round_index) is int and round_index>=1,
             "Complete pinned movement scene required")
    _require(isinstance(intents,tuple) and intents and all(isinstance(i,MoveIntent) for i in intents)
             and len({i.actor_id for i in intents})==len(intents),"Typed distinct movement intents required")
    _require(isinstance(allowances,tuple) and all(isinstance(a,MovementAllowance) for a in allowances)
             and len({a.actor_id for a in allowances})==len(allowances),"Typed distinct allowances required")
    grants={a.actor_id:a for a in allowances}
    nodes={n.entity_id:n for n in snapshot.nodes if n.kind=="actor"}
    shapes={a.actor_id:a for a in scene.actors}
    _require(set(nodes)==set(shapes) and all(s.d1_ft==s.d2_ft for s in shapes.values()),
             "Missing occupancy or unsupported noncircular swept contact")
    _require(len({n.z_ft for n in nodes.values()})==1,"Nonplanar movement unavailable")
    # Until solid swept-box oracle is implemented, never silently walk through one.
    _require(all(o.solid is False for o in snapshot.objects),"Solid or unknown obstacle movement unavailable")
    _require({n.entity_id for n in snapshot.nodes if n.kind=="object"}==
             {o.object_id for o in snapshot.objects},"Missing object occupancy")
    positions={k:_point(n) for k,n in nodes.items()}
    starts=dict(positions)
    radii={k:s.d1_ft/2 for k,s in shapes.items()}
    velocities={k:(0.0,0.0) for k in nodes}
    pairs=[(a,b) for i,a in enumerate(nodes) for b in tuple(nodes)[i+1:]]
    for a,b in pairs:
        _require(hypot(positions[a][0]-positions[b][0],positions[a][1]-positions[b][1])
                 >= radii[a]+radii[b]-CONTACT_FT,"Initial occupied overlap")
    for k,p in positions.items():
        r=radii[k]
        _require(all(lo+r<=v<=hi-r for lo,v,hi in zip(scene.lower[:2],p[:2],scene.upper[:2])),
                 "Initial footprint outside bounds")
    for i in intents:
        k=i.actor_id; grant=grants.get(k)
        _require(k in nodes and grant is not None and grant.round_index==round_index
                 and grant.profile_ref==scene.profile_ref,"Missing current movement authority")
        p=positions[k]; q=i.destination; r=radii[k]
        _require(q[2]==p[2] and all(lo+r<=v<=hi-r for lo,v,hi in zip(scene.lower[:2],q[:2],scene.upper[:2])),
                 "Destination outside planar footprint bounds")
        dx,dy=q[0]-p[0],q[1]-p[1]
        budget=grant.feet/2 if i.maneuver=="FIGHTING_WITHDRAWAL" else grant.feet
        _require(hypot(dx,dy)<=budget,"Movement allowance exceeded")
        velocities[k]=(dx,dy)
    remaining=1.0
    stopped=set()
    def advance(t):
        for k,p in tuple(positions.items()):
            v=velocities[k]
            positions[k]=(p[0]+v[0]*t,p[1]+v[1]*t,p[2])
    while remaining>0:
        contacts=[]
        for a,b in pairs:
            t=_circle_contact(positions[a],positions[b],velocities[a],velocities[b],
                              radii[a]+radii[b],remaining)
            if t is not None: contacts.append((t,a,b))
        if not contacts:
            advance(remaining)
            break
        first=min(t for t,_,_ in contacts)
        advance(first); remaining=max(0.0,remaining-first)
        affected={k for t,a,b in contacts if abs(t-first)<=1e-12 for k in (a,b)
                  if velocities[k]!=(0.0,0.0)}
        _require(bool(affected),"Unresolved simultaneous contact")
        for k in affected: velocities[k]=(0.0,0.0)
        stopped.update(affected)
    for a,b in pairs:
        _require(hypot(positions[a][0]-positions[b][0],positions[a][1]-positions[b][1])
                 >= radii[a]+radii[b]-CONTACT_FT,"Unresolved final occupied overlap")
    receipts=tuple(MoveReceipt(i.actor_id,starts[i.actor_id],positions[i.actor_id],
                   hypot(positions[i.actor_id][0]-starts[i.actor_id][0],
                         positions[i.actor_id][1]-starts[i.actor_id][1]),
                   i.maneuver,i.actor_id in stopped) for i in intents)
    if positions==starts: return snapshot,receipts
    updated=tuple(replace(n,x_ft=positions[n.entity_id][0],y_ft=positions[n.entity_id][1])
                  if n.entity_id in positions else n for n in snapshot.nodes)
    return replace(snapshot,nodes=updated,graph_snapshot_version=snapshot.graph_snapshot_version+1),receipts
