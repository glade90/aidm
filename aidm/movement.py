"""DES-018.7 fixture-only planar movement using existing spatial authority.

Geometry accepts explicit trusted per-round allowances, not encumbrance guesses.
A batch represents simultaneous paths with constant speed over a common phase.
A single path uses the same solver against stationary occupancy. Contact stops
all involved moving actors; recompute subsequent contacts after each stop.
Convex occupied footprints use deterministic continuous contact.
"""
from dataclasses import dataclass, replace
from math import hypot, sqrt, radians, degrees, atan2, cos, sin, pi, isfinite, ulp
from types import SimpleNamespace
from aidm.geometry import _require, _finite, _label
from aidm.computed_geometry import CONTACT_FT, _point

@dataclass(frozen=True, slots=True)
class MovementAllowance:
    actor_id: str
    round_index: int
    feet: float
    source_ref: str
    profile_ref: str
    state_version: int | None = None

    def __post_init__(self):
        _require(all(_label(v) for v in (self.actor_id,self.source_ref,self.profile_ref))
                 and type(self.round_index) is int and self.round_index >= 1
                 and _finite(self.feet) and self.feet >= 0
                 and (self.state_version is None or type(self.state_version) is int and self.state_version>=0),
                 "Invalid authorised allowance")

def fixture_encumbrance_allowance(actor_id, round_index, encumbrance_cn, decision, profile_ref):
    """Synthetic Bookkeeper adapter consuming an exact approved RI-003 row.

    The supplied coin count is a test input, never a calculated live loadout.
    No rate constants or fallback are maintained here.
    """
    from aidm.rule_profiles import RuleDecision
    _require(isinstance(decision, RuleDecision) and decision.key==("RI-003","v1.0")
             and decision.scope==("CHARACTER_MOVEMENT","ENCUMBRANCE_RATE_SOURCE")
             and decision.kind=="INTERPRETATION" and type(encumbrance_cn) is int
             and encumbrance_cn>=0, "Explicit RI-003 fixture encumbrance authority required")
    band=next(b for b in decision.selected_value["bands"]
              if b["max_cn"] is None or encumbrance_cn<=b["max_cn"])
    return MovementAllowance(actor_id,round_index,band["feet"],
                             decision.rule_id+"@"+decision.revision,profile_ref)

@dataclass(frozen=True, slots=True)
class MoveIntent:
    actor_id: str
    destination: tuple[float,float,float]
    maneuver: str = "NORMAL"
    approach_target: str | None = None
    waypoints: tuple = ()
    coordinated: bool = False
    contact_arc_degrees: float | None = None
    claimed_feet: float | None = None  # model's own distance claim; never trusted

    def __post_init__(self):
        _require(self.claimed_feet is None or (type(self.claimed_feet) in (int,float) and _finite(self.claimed_feet)
                                                and self.claimed_feet>=0), "Invalid distance claim")
        _require(isinstance(self.waypoints, tuple)
                 and type(self.coordinated) is bool
                 and (not self.coordinated or self.maneuver=="NORMAL")
                 and (self.contact_arc_degrees is None or
                      (self.coordinated and self.approach_target is not None and not self.waypoints
                       and _finite(self.contact_arc_degrees) and 0<abs(self.contact_arc_degrees)<=360))
                 and (not self.waypoints or self.approach_target is not None or self.coordinated)
                 and all(isinstance(p, tuple) and len(p)==3 and all(_finite(x) for x in p)
                         for p in self.waypoints), "Invalid approach path")
        _require(_label(self.actor_id) and isinstance(self.destination,tuple)
                 and len(self.destination)==3 and all(_finite(x) for x in self.destination)
                 and self.maneuver in ("NORMAL","FIGHTING_WITHDRAWAL","RETREAT","DEFEND_POSITION")
                 and (self.approach_target is None or (_label(self.approach_target)
                      and self.approach_target!=self.actor_id and self.maneuver=="NORMAL")),
                 "Invalid movement intent")

@dataclass(frozen=True, slots=True)
class MoveReceipt:
    actor_id: str
    origin: tuple
    destination: tuple
    actual_feet: float
    maneuver: str
    stopped_at_contact: bool
    waypoints: tuple = ()
    contact_ids: tuple = ()
    approach_target: str | None = None
    contact_arc_degrees: float | None = None

def _support(s,t):
    u=t-radians(s.orientation_degrees)
    if getattr(s,"box",False):
        return (abs(s.d1_ft*cos(u))+abs(s.d2_ft*sin(u)))/2
    return hypot(s.d1_ft*cos(u),s.d2_ft*sin(u))/2

def _circle(s):
    return not getattr(s,"box",False) and s.d1_ft==s.d2_ft

def _axis_separated(p,q,sa,sb,relative_velocity=(0.0,0.0),remaining=0.0):
    """Conservative swept-axis rejection only; exact solver owns near contact.

    On either cardinal separating axis, the projected relative segment must
    remain wholly outside the sum of both support radii. The rounding guard
    also covers large coordinates; ambiguous and nonfinite cases fall through.
    """
    for i,angle in enumerate((0,pi/2)):
        start=p[i]-q[i]
        end=start+relative_velocity[i]*remaining
        extent=_support(sa,angle)+_support(sb,angle)
        scale=max(abs(p[i]),abs(q[i]),abs(start),abs(end),extent,1.0)
        if not isfinite(scale):
            continue
        margin=CONTACT_FT+16*ulp(scale)
        if min(start,end)>extent+margin or max(start,end)<-extent-margin:
            return True
    return False


def footprint_gap(a,sa,b,sb):
    """Signed separating support gap for planar convex ellipses.

    Exact for circles. For ellipses maximise separating-axis support gap
    using bounded angular refinement. Near unresolved numerical contact
    return unknown rather than invent reach. Cardinal axes included exactly.
    """
    dx,dy=b[0]-a[0],b[1]-a[1]
    if _circle(sa) and _circle(sb):
        return hypot(dx,dy)-(sa.d1_ft+sb.d1_ft)/2
    def gap(t):
        return dx*cos(t)+dy*sin(t)-_support(sa,t)-_support(sb,t)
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
    separation=hypot(dx,dy)
    gap=separation-r
    c=gap*(separation+r)
    dot=dx*vx+dy*vy
    speed=vx*vx+vy*vy
    if gap<=CONTACT_FT:
        return 0.0 if dot<0 else None
    if speed==0 or dot>=0: return None
    disc=dot*dot-speed*c
    if disc<0: return None
    t=c/(-dot+sqrt(disc))
    # Replaying a preview endpoint can put the computed root a few ulps
    # beyond the leg. Use the same contact tolerance as the refreshed graph.
    if t > remaining and hypot(dx+vx*remaining,dy+vy*remaining)-r <= CONTACT_FT:
        return remaining
    return t if 0<=t<=remaining else None

def _contact(p,q,v,w,sa,sb,remaining):
    if _circle(sa) and _circle(sb):
        return _circle_contact(p,q,v,w,(sa.d1_ft+sb.d1_ft)/2,remaining)
    vx,vy=v[0]-w[0],v[1]-w[1]
    if vx==vy==0: return None
    if _axis_separated(p,q,sa,sb,(vx,vy),remaining):
        return None
    def gap(t):
        return footprint_gap((p[0]+vx*t,p[1]+vy*t),sa,q,sb)
    # The separation support maximum is convex along a straight path.
    # Locate its minimum, then bracket the first zero on the descending limb.
    start=gap(0)
    lo,hi=0.0,remaining
    for _ in range(72):
        l=(2*lo+hi)/3; r=(lo+2*hi)/3
        if gap(l)<=gap(r): hi=r
        else: lo=l
    bottom=(lo+hi)/2
    if gap(remaining)<gap(bottom): bottom=remaining
    minimum=gap(bottom)
    if start<=CONTACT_FT:
        return 0.0 if minimum<start-CONTACT_FT else None
    if minimum>CONTACT_FT: return None
    lo,hi=0.0,bottom
    for _ in range(72):
        mid=(lo+hi)/2
        if gap(mid)>CONTACT_FT: lo=mid
        else: hi=mid
    return hi

def _arc_position(p,center,angle):
    x,y=p[0]-center[0],p[1]-center[1]
    return (center[0]+x*cos(angle)-y*sin(angle),
            center[1]+x*sin(angle)+y*cos(angle),p[2])


def _curved_contact(position_a,position_b,sa,sb,speed,remaining):
    """Conservative continuous swept intersection via a Lipschitz gap bound.

    Signed footprint separation changes by at most the sum of centre travel.
    Certify clear intervals at their midpoint; otherwise bisect, left first.
    At unresolved numerical precision stop on the verified safe side. This
    also handles boxes and ellipses as obstacles to circular contact arcs.
    """
    def search(lo,hi,depth):
        mid=(lo+hi)/2
        gap=footprint_gap(position_a(mid),sa,position_b(mid),sb)
        if gap > speed*(hi-lo)/2+CONTACT_FT:
            return None
        if depth>=42 or speed*(hi-lo)<=CONTACT_FT/4:
            return lo
        result=search(lo,mid,depth+1)
        return result if result is not None else search(mid,hi,depth+1)
    return search(0.,remaining,0)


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
    _require(set(nodes)==set(shapes),"Missing actor occupancy")
    # Preserve original corpse nodes while excluding retired occupancy.
    nodes={k:n for k,n in nodes.items() if k not in scene.nonblocking_actor_ids}
    _require(bool(nodes),"No active occupancy")
    shapes={k:v for k,v in shapes.items() if k in nodes}
    _require(len({n.z_ft for n in nodes.values()})==1,"Nonplanar movement unavailable")
    _require(all(o.solid is not None and (not o.solid or o.footprint is not None)
                 for o in snapshot.objects),"Unknown obstacle occupancy")
    _require({n.entity_id for n in snapshot.nodes if n.kind=="object"}==
             {o.object_id for o in snapshot.objects},"Missing object occupancy")
    positions={k:_point(n) for k,n in nodes.items()}
    for obj in snapshot.objects:
        if not obj.solid: continue
        n=next(n for n in snapshot.nodes if n.entity_id==obj.object_id)
        _require(n.z_ft==next(iter(positions.values()))[2],"Unsupported nonplanar obstacle")
        positions[obj.object_id]=_point(n)
        shapes[obj.object_id]=SimpleNamespace(d1_ft=obj.footprint.width_ft,
            d2_ft=obj.footprint.depth_ft,orientation_degrees=0,box=True)
    starts=dict(positions)
    velocities={k:(0.0,0.0) for k in positions}
    pairs=[(a,b) for i,a in enumerate(positions) for b in tuple(positions)[i+1:]
           if a in nodes or b in nodes]
    def nonoverlapping(a,b):
        # Disjoint projections prove no overlap; near pairs retain exact gap.
        return ((not (_circle(shapes[a]) and _circle(shapes[b]))
                 and _axis_separated(positions[a],positions[b],shapes[a],shapes[b]))
                or footprint_gap(positions[a],shapes[a],positions[b],shapes[b])>=-CONTACT_FT)
    def inside(k,p):
        shape=shapes[k]
        return all(lo+_support(shape,t)<=v<=hi-_support(shape,t)
                   for lo,v,hi,t in zip(scene.lower[:2],p[:2],scene.upper[:2],(0,pi/2)))
    for a,b in pairs:
        _require(nonoverlapping(a,b),"Initial occupied overlap")
    for k in nodes:
        _require(inside(k,positions[k]),"Initial footprint outside bounds")
    # Split the common phase at every bend. Each actor travels at its
    # own constant speed until first contact, including across tied turns.
    paths = {}
    arcs = {}
    # An arc's anchor must stay fixed during the phase. A moving anchor in
    # tied initiative invalidates this particular declared path.
    moving_anchors={i.actor_id for i in intents if i.contact_arc_degrees is not None
                    or i.waypoints or i.destination!=starts.get(i.actor_id)}
    times = {1.0}
    for i in intents:
        k=i.actor_id; grant=grants.get(k)
        _require(k in nodes and grant is not None and grant.round_index==round_index
                 and grant.profile_ref==scene.profile_ref,"Missing current movement authority")
        p=positions[k]
        if i.contact_arc_degrees is not None:
            anchor=i.approach_target
            _require(anchor in nodes and anchor not in moving_anchors
                     and _circle(shapes[k]) and _circle(shapes[anchor]),
                     "Contact arc requires stationary circular actor footprints")
            center=positions[anchor]
            radius=hypot(p[0]-center[0],p[1]-center[1])
            _require(abs(radius-(shapes[k].d1_ft+shapes[anchor].d1_ft)/2)<=CONTACT_FT,
                     "Contact arc requires current footprint contact")
            angle=radians(i.contact_arc_degrees)
            _require(radius*abs(angle)<=grant.feet,"Movement allowance exceeded")
            # Exact extrema of the circular arc and endpoint are sufficient
            # for planar rectangular bounds.
            start_angle=atan2(p[1]-center[1],p[0]-center[0])
            extrema=[angle]
            for axis_angle in (0,pi/2,pi,3*pi/2):
                delta=(axis_angle-start_angle)%(2*pi) if angle>0 else -((start_angle-axis_angle)%(2*pi))
                if abs(delta)<=abs(angle):
                    extrema.append(delta)
            _require(all(inside(k,_arc_position(p,center,d)) for d in extrema),
                     "Destination outside planar footprint bounds")
            arcs[k]=(anchor,angle,radius)
            paths[k]=[]
            continue
        legs=[]
        total=0.0
        for q in (*i.waypoints, i.destination):
            _require(q[2]==p[2] and inside(k,q),
                     "Destination outside planar footprint bounds")
            length=hypot(q[0]-p[0],q[1]-p[1])
            if length:
                total+=length
                legs.append((total,q))
            p=q
        _require(i.maneuver!="DEFEND_POSITION" or not total,"Defend position cannot move")
        budget=grant.feet/2 if i.maneuver=="FIGHTING_WITHDRAWAL" else grant.feet
        _require(total<=budget,"Movement allowance exceeded")
        paths[k]=[(cost/total,q) for cost,q in legs]
        times.update(t for t,_ in paths[k])

    stopped=set()
    hits={k:set() for k in paths}
    bends={k:[] for k in paths}
    travelled={k:0.0 for k in paths}
    swept={k:0.0 for k in arcs}
    previous=0.0
    for end in sorted(times):
        remaining=end-previous
        origins=dict(positions)
        for k,path in paths.items():
            if not path or k in stopped:
                continue
            arrival,q=path[0]
            velocities[k]=tuple((q[j]-positions[k][j])/(arrival-previous) for j in (0,1))
        while remaining>0:
            def advancing(k):
                return velocities[k]!=(0.0,0.0) or (k in arcs and k not in stopped)

            def point_at(k,t):
                p=positions[k]
                if k in arcs and k not in stopped:
                    anchor,angle,_=arcs[k]
                    return _arc_position(p,positions[anchor],angle*t)
                v=velocities[k]
                return (p[0]+v[0]*t,p[1]+v[1]*t,p[2])

            def speed(k):
                if k in arcs and k not in stopped:
                    return abs(arcs[k][1])*arcs[k][2]
                return hypot(*velocities[k])

            contacts=[]
            for a,b in pairs:
                if not advancing(a) and not advancing(b): continue
                curved_a=a in arcs and a not in stopped
                curved_b=b in arcs and b not in stopped
                if curved_a or curved_b:
                    # The explicitly validated stationary anchor remains in
                    # exact contact throughout that arc by construction.
                    if (curved_a and arcs[a][0]==b) or (curved_b and arcs[b][0]==a):
                        continue
                    t=_curved_contact(lambda t:point_at(a,t),lambda t:point_at(b,t),
                                      shapes[a],shapes[b],speed(a)+speed(b),remaining)
                else:
                    t=_contact(positions[a],positions[b],velocities[a],velocities[b],
                               shapes[a],shapes[b],remaining)
                if t is not None: contacts.append((t,a,b))
            first=min((t for t,_,_ in contacts),default=remaining)
            updates={k:point_at(k,first) for k in positions if advancing(k)}
            for k in arcs:
                if k not in stopped:
                    swept[k]+=arcs[k][1]*first
            positions.update(updates)
            remaining=max(0.0,remaining-first)
            affected=set()
            for t,a,b in contacts:
                if abs(t-first)>1e-12: continue
                for k,other in ((a,b),(b,a)):
                    if advancing(k):
                        affected.add(k)
                        hits[k].add(other)
            for k in affected: velocities[k]=(0.0,0.0)
            stopped.update(affected)
        for k,path in paths.items():
            if k not in stopped and path and path[0][0]==end:
                _,positions[k]=path.pop(0)
                if path: bends[k].append(positions[k])
            if k in arcs:
                travelled[k]=abs(swept[k])*arcs[k][2]
            else:
                travelled[k]+=hypot(positions[k][0]-origins[k][0],positions[k][1]-origins[k][1])
        previous=end
    for a,b in pairs:
        _require(nonoverlapping(a,b),"Unresolved final occupied overlap")
    receipts=tuple(MoveReceipt(k,starts[k],positions[k],travelled[k],i.maneuver,
                   k in stopped,tuple(bends[k]),tuple(sorted(hits[k])),i.approach_target,
                   None if k not in arcs else degrees(swept[k]))
                   for i in intents for k in (i.actor_id,))
    if positions==starts: return snapshot,receipts
    updated=tuple(replace(n,x_ft=positions[n.entity_id][0],y_ft=positions[n.entity_id][1])
                  if n.entity_id in positions else n for n in snapshot.nodes)
    return replace(snapshot,nodes=updated,graph_snapshot_version=snapshot.graph_snapshot_version+1),receipts
