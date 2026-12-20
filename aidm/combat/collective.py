"""CB-02 collective planning: observational context and referee-only feedback.

No species policy, tactical ranking or mechanically assumed intelligence.
"""
from dataclasses import asdict, replace
from math import copysign, degrees, dist, hypot, pi

from aidm.geometry import SpatialError


def collective_context(engine, required, context, grants):
    graph=engine.spatial_provider
    snap=graph.snapshot()
    scene=graph._scene
    side=engine._actors[required[0]].side_id
    names=context["target_names"]
    nodes={n.entity_id:n for n in snap.nodes}
    shapes={a.actor_id:a for a in scene.actors}
    actors=[]
    for ident in names:
        if ident not in shapes or ident in scene.nonblocking_actor_ids:
            continue
        node,shape=nodes[ident],shapes[ident]
        own=engine._actors[ident].side_id==side
        row={"actor_id":ident,"relationship":"ALLY" if own else "OPPONENT",
             "position_ft":[node.x_ft,node.y_ft,node.z_ft],
             "footprint_ft":[shape.d1_ft,shape.d2_ft],
             "orientation_degrees":shape.orientation_degrees,
             "height_ft":shape.height_ft}
        if own:
            actor=engine._actors[ident]
            row.update({"can_declare":engine.can_declare(ident),
                        "group_id":actor.group_id,"source_ref":actor.tactical_source_ref,
                        "special_action_refs":list(actor.special_action_refs),
                        "allowance_ft":grants[ident].feet if ident in grants else None})
        actors.append(row)
    objects=[]
    for obj in snap.objects:
        if not any(graph.get_facts(i,obj.object_id).has_line_of_sight is True for i in required):
            continue
        n=nodes[obj.object_id]
        objects.append({"object_id":obj.object_id,"kind":obj.object_kind,
                        "position_ft":[n.x_ft,n.y_ft,n.z_ft],"solid":obj.solid,
                        "footprint":asdict(obj.footprint) if obj.footprint else None})
    previous=engine._collective_assessments.get(side)
    past=[]
    if engine.round_index>1:
        for event in engine.journal_for_round(engine.round_index-1):
            if event.kind=="MOVEMENT_COMMITTED":
                for receipt in event.details.get("receipts",()):
                    if receipt["actor_id"] in required:
                        past.append({**receipt,"contact_ids":[x for x in receipt.get("contact_ids",())
                                     if x in names or any(o["object_id"]==x for o in objects)]})
    return {"collective_tactics":{
        "assessment_required":previous is None,"previous_assessment":previous,
        "engaged_normal_reposition_allowed":True,
        "engaged_rule":"Owner 20 Dec 2026: continuous contact; fixed circular actor footprints only; no withdrawal or extra attack.",
        "side":side,"frame":snap.nodes[0].frame_id,"actors":actors,"objects":objects,
        "scene_review_ref":scene.reviewed_scene_ref,"profile_ref":scene.profile_ref,
        "previous_actual_paths":past,
        "contact_pairs":[[i,t] for i in required for t in names if i!=t and
                         graph.get_facts(i,t).melee_eligible is True],
    }}


def fit_route(engine, order):
    """Fit a model-proposed explicit path inside the referee's legal envelope.

    The model chooses intent (target, lane, purpose); Python owns the
    arithmetic. A path longer than the actor's allowance, leaving the
    footprint bounds, or off the actor's plane is stopped where it stops being
    legal, as a creature walking the intended route would. Nothing is invented:
    the result is a prefix of the proposed route and every change is returned
    as a factual note for the single collective repair. Returns (order, notes).
    """
    from aidm.movement import _support
    move=getattr(order,"movement",None)
    if move is None or not move.coordinated or move.maneuver!="NORMAL":
        return order,[]
    grant=next((g for g in engine.current_movement_grants() if g.actor_id==order.actor_id),None)
    graph=engine.spatial_provider
    snap=graph.snapshot()
    nodes={n.entity_id:n for n in snap.nodes}
    if grant is None or order.actor_id not in nodes:
        return order,[]
    start=(nodes[order.actor_id].x_ft,nodes[order.actor_id].y_ft,nodes[order.actor_id].z_ft)
    budget=grant.feet-1e-9
    if move.contact_arc_degrees is not None:
        anchor=nodes.get(move.approach_target)
        radius=0.0 if anchor is None else hypot(start[0]-anchor.x_ft,start[1]-anchor.y_ft)
        angle=move.contact_arc_degrees
        if radius<=0 or radius*abs(angle)*pi/180<=budget:
            return order,[]
        limit=degrees(budget/radius)
        return replace(order,movement=replace(move,contact_arc_degrees=copysign(limit,angle))),[
            {"actor_id":order.actor_id,"code":"ARC_CLIPPED_TO_ALLOWANCE",
             "proposed_arc_degrees":angle,"actual_contact_arc_degrees":copysign(limit,angle),
             "allowance_ft":grant.feet}]
    shape=next((a for a in graph._scene.actors if a.actor_id==order.actor_id),None)
    if shape is None:
        return order,[]
    lower,upper=graph._scene.lower,graph._scene.upper
    bounds=[(lower[j]+_support(shape,t),upper[j]-_support(shape,t)) for j,t in ((0,0),(1,pi/2))]
    points=[(*q[:2],start[2]) for q in (*move.waypoints,move.destination)]
    proposed=sum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip((start,*points),points))
    here,spent,fitted,reasons=start,0.0,[],[]
    for q in points:
        length=hypot(q[0]-here[0],q[1]-here[1])
        fraction=1.0
        if length>budget-spent:
            fraction=(budget-spent)/length
            reasons.append("ALLOWANCE")
        for j,(lo,hi) in enumerate(bounds):
            if q[j]>hi and q[j]>here[j]:
                limit=(hi-here[j])/(q[j]-here[j])
            elif q[j]<lo and q[j]<here[j]:
                limit=(lo-here[j])/(q[j]-here[j])
            else:
                continue
            if limit<fraction:
                fraction,reasons=max(0.0,limit),["BOUNDS"]
        if fraction<1.0:
            fitted.append(tuple(a+(b-a)*fraction for a,b in zip(here,q)))
            break
        fitted.append(q)
        spent+=length
        here=q
    if tuple(fitted)==tuple(move.waypoints)+(move.destination,):
        return order,[]
    note={"actor_id":order.actor_id,"code":"PATH_CLIPPED_BY_REFEREE","reasons":reasons or ["PLANE"],
          "proposed_feet":round(proposed,6),"allowance_ft":grant.feet,
          "actual_destination":fitted[-1]}
    if not reasons:
        return replace(order,movement=replace(move,destination=fitted[-1],waypoints=tuple(fitted[:-1]))),[]
    return replace(order,movement=replace(move,destination=fitted[-1],waypoints=tuple(fitted[:-1]))),[note]


def review_collective(engine, proposal, orders, context, notes=()):
    """Return candidate assessment and observed batch discrepancies.

    Collision truncation is mechanically legal; model gets one opportunity to
    improve the whole plan. A valid partial advance may be accepted afterward.
    No graph or action budget is committed here.
    """
    from aidm.combat.party_plan import PlanError, ASSESSMENT_FIELDS
    from aidm.computed_geometry import CONTACT_FT
    prior=context["collective_tactics"]["previous_assessment"]
    assessment=proposal.assessment if proposal.assessment is not None else prior
    if (not isinstance(assessment,dict) or set(assessment)!=set(ASSESSMENT_FIELDS)
            or any(not isinstance(v,str) or not 0<len(v.strip())<=300 for v in assessment.values())):
        raise PlanError("STRATEGIC_ASSESSMENT_REQUIRED")
    moves=tuple(o.movement for o in orders if o.movement is not None
                and o.movement.maneuver!="DEFEND_POSITION")
    if not moves:
        return assessment,[]
    graph=engine.spatial_provider
    try:
        receipts,facts=graph.preview_batch(moves,engine.current_movement_grants(),
            expected_version=context["graph_version"],round_index=engine.round_index)
    except SpatialError as exc:
        raise PlanError("MOVEMENT_PATH_REJECTED",detail=str(exc)) from None
    observed={r["actor_id"] for r in context["collective_tactics"]["actors"]}
    observed.update(o["object_id"] for o in context["collective_tactics"]["objects"])
    by_actor={o.actor_id:o for o in orders}
    feedback=[]
    for m,r in zip(moves,receipts):
        target=by_actor[m.actor_id].target_id
        fact=facts.get((m.actor_id,target))
        melee=by_actor[m.actor_id].action=="ATTACK_MELEE"
        reached=bool(fact and fact.melee_eligible and fact.has_line_of_sight)
        truncated=(abs(m.contact_arc_degrees-r.contact_arc_degrees)>1e-7
                   if m.contact_arc_degrees is not None else dist(m.destination,r.destination)>CONTACT_FT)
        if truncated and (m.contact_arc_degrees is not None or not (melee and reached)):
            feedback.append({"actor_id":m.actor_id,"target_id":target,
                             "actual_destination":r.destination,"actual_feet":r.actual_feet,
                             "actual_contact_arc_degrees":r.contact_arc_degrees,
                             "contact_ids":[k for k in r.contact_ids if k in observed],
                             "unobserved_blocker":any(k not in observed for k in r.contact_ids),
                             "target_melee_eligible":reached,
                             "target_distance_ft":None if fact is None else fact.distance_ft})
    # Referee route adjustments are mechanically legal and cost no model call
    # by themselves. They accompany obstruction feedback when a repair happens.
    return assessment,(list(notes)+feedback if feedback else [])
