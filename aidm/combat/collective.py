"""CB-02 collective planning: observational context and referee-only feedback.

No species policy, tactical ranking or mechanically assumed intelligence.
"""
from dataclasses import asdict
from math import dist

from aidm.geometry import SpatialError
from aidm.turn_trace import span
import logging
LOG=logging.getLogger(__name__)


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
        own=engine._actors[ident].side_id==side and not engine.has_turned(ident)
        row={"actor_id":ident,"relationship":"ALLY" if own else "OPPONENT",
             **({"turned_on_its_own_side":True} if engine.has_turned(ident) else {}),
             "position_ft":[node.x_ft,node.y_ft,node.z_ft],
             "footprint_ft":[shape.d1_ft,shape.d2_ft],
             "orientation_degrees":shape.orientation_degrees,
             "height_ft":shape.height_ft}
        if own:
            actor=engine._actors[ident]
            row.update({"can_declare":engine.can_declare(ident),
                        "group_id":actor.group_id,"source_ref":actor.tactical_source_ref,
                        "special_action_refs":list(actor.special_action_refs),
                        "allowance_ft":grants[ident].feet if ident in grants
                            and engine.effect_denial(ident,"MOVE") is None else None})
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
                         graph.get_facts(i,t).melee_eligible is True and
                         # DES-018.2.3: contact with an opponent this combatant cannot see is not an attack option.
                         (engine._actors[t].side_id==side or engine._observer_sees(i,t))],
    }}


def review_collective(engine, proposal, orders, context):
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
    return assessment,feedback


def _route_summary(results,waves):
    """What the owner's trace shows of the movement stage: each combatant's reasons, round trips, tokens and time,
    and each wave's timing. Request bodies are in the model-call rows. A diagnostic only; never raises."""
    try:
        from aidm.combat.destination_step import outcome_summary, stage_totals
        return {"totals":stage_totals(results,waves),"outcomes":[outcome_summary(r) for r in results],"waves":waves}
    except Exception:
        return {}


def resolve_routes(agent, engine, context, proposal):
    """Per-combatant goal and route planning after the team call.

    The team call chose targets and weapons only. Each attacker that is not yet in
    contact is planned by `agent.step_resolver` (model plans, Python validates).
    No route is ever invented or corrected here. A combatant whose step fails
    twice (owner ruling) stays stationary: its order becomes HOLD, with the reasons logged and traced.
    A missing resolver is a configuration error and fails the plan.
    """
    from dataclasses import replace
    from aidm.combat.party_plan import PlanError
    in_contact={tuple(pair) for pair in context["collective_tactics"]["contact_pairs"]}
    rows={o.actor_id:{"target_id":o.target_id,"weapon_ref":o.weapon_ref,"tactical_reason":o.tactical_reason}
          for o in proposal.orders if o.action=="ATTACK_MELEE" and o.target_id is not None
          and (o.actor_id,o.target_id) not in in_contact}
    if not rows:
        return proposal,None
    resolver=getattr(agent,"step_resolver",None)
    if resolver is None:
        raise PlanError("STEP_RESOLVER_UNAVAILABLE")
    order=[o.actor_id for o in proposal.orders if o.actor_id in rows]
    with span("resolve_routes",{"attackers":rows,"order":order}) as seen:
        results,intents,waves=resolver(engine,context,rows,order)
        seen.update(_route_summary(results,waves))
    try:
        # Always on, like the other movement_timing lines: what the stage cost, whether or not a trace is armed.
        from aidm.combat.destination_step import stage_totals
        LOG.warning("movement_timing step_stage actors=%(actors)d waves=%(waves)d round_trips=%(round_trips)d "
                    "input_tokens=%(input_tokens)d output_tokens=%(output_tokens)d provider_s=%(provider_s).3f "
                    "geometry_tool_s=%(geometry_tool_s).3f wall_s=%(wall_s).3f unresolved=%(unresolved)d",
                    stage_totals(results,waves))
    except Exception:
        pass
    moves={m.actor_id:m for m in intents}
    failed={r["actor_id"]:r for r in results if not r["accepted"]}
    orders=[]
    for o in proposal.orders:
        if o.actor_id in failed:
            # Two failed attempts: the combatant stays where it is and does not attack (it is not in contact).
            # Python plans no route and picks no substitute; the reason is logged and traced.
            attempts=failed[o.actor_id]["attempts"]
            reasons=[a.get("validation") for a in attempts]
            LOG.warning("collective_step_failed actor=%s target=%s attempts=%s -> stays stationary, no attack",
                        o.actor_id,o.target_id,reasons)
            note=f"Movement step failed twice ({reasons[-1]}); remains stationary."
            orders.append(replace(o,action="HOLD",weapon_ref=None,target_id=None,movement=None,approach=False,
                                  target_only=False,tactical_reason=note[:240]))
        else:
            orders.append(replace(o,movement=moves.get(o.actor_id)))
    trace={"results":results,"waves":waves,"stationary":{k:[a.get("validation") for a in v["attempts"]]
                                                          for k,v in failed.items()}}
    return replace(proposal,orders=tuple(orders)),trace
