"""Bounded planar detours for semantic approaches, in the pinned scene."""
from heapq import heappop, heappush
from math import cos, sin, pi, dist
from types import SimpleNamespace

from aidm.computed_geometry import CONTACT_FT, _point
from aidm.geometry import SpatialError
from aidm.movement import MoveIntent, _circle, _contact, _support, footprint_gap, resolve_moves


def _corners(center, mover, obstacle):
    """Intersect neighbouring supporting lines of the expanded obstacle.

    The polygon encloses the forbidden region for the mover's centre.
    A tiny clearance keeps tangent edges from triggering first contact.
    """
    step = pi / 8
    for i in range(16):
        a, b = i * step, (i + 1) * step
        u, v = (_support(mover, t) + _support(obstacle, t) + 8 * CONTACT_FT
                for t in (a, b))
        yield (center[0] + (u*sin(b) - v*sin(a))/sin(step),
               center[1] + (v*cos(a) - u*cos(b))/sin(step), center[2])


def detour(snapshot, scene, actor, target, grants, round_index, best):
    """Explore turns around encountered blockers, retaining the straight fallback."""
    shapes = {a.actor_id: a for a in scene.actors if a.actor_id not in scene.nonblocking_actor_ids}
    for obj in snapshot.objects:
        if obj.solid:
            shapes[obj.object_id] = SimpleNamespace(box=True, orientation_degrees=0,
                d1_ft=obj.footprint.width_ft, d2_ft=obj.footprint.depth_ft)
    centers = {n.entity_id: _point(n) for n in snapshot.nodes if n.entity_id in shapes}
    start, goal = centers[actor], centers[target]
    mover = shapes[actor]
    budget = next(g.feet for g in grants if g.actor_id == actor)
    limits = tuple((scene.lower[j]+_support(mover,t), scene.upper[j]-_support(mover,t))
                   for j,t in enumerate((0, pi/2)))

    def gap(p):
        return max(0., footprint_gap(p, mover, goal, shapes[target]))

    # During search only, clip trial edges against the same enclosing
    # polygons used for turns. Avoid the costly ellipse minimisation on
    # rejected edges. Target contact and full candidate validation stay exact.
    planes = {}
    for k, shape in shapes.items():
        if k not in (actor,target) and not (_circle(mover) and _circle(shape)):
            planes[k] = tuple((cos(t), sin(t), _support(mover,t)+_support(shape,t))
                              for t in (i*pi/8 for i in range(16)))

    def polygon_entry(p, velocity, center, bounds):
        lo, hi = 0., 1.
        for x,y,extent in bounds:
            room = extent - (p[0]-center[0])*x - (p[1]-center[1])*y
            speed = velocity[0]*x + velocity[1]*y
            if speed > 0:
                hi = min(hi,room/speed)
            elif speed < 0:
                lo = max(lo,room/speed)
            elif room < 0:
                return None
            if hi < lo:
                return None
        return lo

    def first_hit(p, q):
        velocity = (q[0]-p[0], q[1]-p[1])
        hits = []
        for k, center in centers.items():
            if k == actor:
                continue
            if k in planes:
                time = polygon_entry(p, velocity, center, planes[k])
            else:
                time = _contact(p, center, velocity, (0.,0.), mover, shapes[k], 1.)
            if time is not None:
                hits.append((time,k))
        return min(hits, default=(1.,None))

    best_gap = gap(best.destination)
    def consider(path, dest, cost):
        nonlocal best, best_gap

        def improves(residual, length):
            return (residual < best_gap-CONTACT_FT or
                    (abs(residual-best_gap)<=CONTACT_FT and length < best.actual_feet))

        if not improves(gap(dest), cost):
            return
        # Revalidate every bend and the total cost under the commit rules.
        intent = MoveIntent(actor,dest,approach_target=target,waypoints=path)
        try:
            _, (candidate,) = resolve_moves(snapshot,scene,(intent,),grants,round_index)
        except SpatialError:
            return
        actual = gap(candidate.destination)
        if improves(actual, candidate.actual_feet):
            best, best_gap = candidate, actual

    frontier = [(0., 0., start, ())]
    costs = {start: 0.}
    rings = {}
    # Limit expansion in enclosed or crowded scenes. Only actual swept
    # collisions introduce candidate turns. Never pass through a contact.
    for _ in range(48):
        if not frontier:
            break
        _, spent, p, path = heappop(frontier)
        if spent > costs[p]:
            continue
        if best_gap <= CONTACT_FT and spent + gap(p) >= best.actual_feet:
            continue
        length = dist(p,goal)
        scale = min(1., (budget-spent-CONTACT_FT)/length)
        if scale <= 0:
            continue
        end = tuple(x + (y-x)*scale for x,y in zip(p,goal))
        time, blocker = first_hit(p,end)
        dest = tuple(x + (y-x)*time for x,y in zip(p,end))
        if path:
            consider(path,dest,spent+dist(p,dest))
        if blocker in (None,target):
            continue
        if blocker not in rings:
            rings[blocker] = tuple(_corners(centers[blocker],mover,shapes[blocker]))
        for turn in rings[blocker]:
            leg = dist(p,turn)
            cost = spent + leg
            if not leg or cost >= costs.get(turn,float("inf"))-CONTACT_FT:
                continue
            fraction, hit = first_hit(p,turn)
            if hit == target or (cost >= budget and fraction*leg >= budget-spent):
                fraction = min(fraction,(budget-spent-CONTACT_FT)/leg)
                point = tuple(x+(y-x)*fraction for x,y in zip(p,turn))
                consider(path,point,spent+leg*fraction)
                continue
            if hit is not None or any(not lo<=x<=hi for x,(lo,hi) in zip(turn,limits)):
                continue
            costs[turn] = cost
            heappush(frontier,(cost+dist(turn,goal),cost,turn,path+(turn,)))
    return best
