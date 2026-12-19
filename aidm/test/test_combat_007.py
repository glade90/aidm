"""COMBAT-007: real reviewed Geometry/Combat, controlled CB-02 packets only."""
import json
from math import dist

import pytest

from aidm.combat.party_plan import (
    INDEPENDENT_MOVEMENT_SCHEMA, MOVEMENT_SCHEMA, MovementOrder, PlanError,
    ask_plan, bind_movement_order, order_dict, plan_context, validate_order,
)
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy, start, declare
from aidm.combat.test.test_movement import movement_plan, managed_order
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.dice import FixedRollSource
from aidm.combat.test.test_movement_generality import general_battle
from aidm.config import load_config
from aidm.movement import MoveIntent
from aidm.movement_live import prepare_playable_fixtures, MOVEMENT_FIXTURE_ID
from aidm.b1_live import prepare_reviewed_battles
from aidm.test.test_all_b1_movement import inputs, approved, OrdinaryModifierDouble
from aidm.web.app import create_chat_app
from fastapi.testclient import TestClient

# Exact five contradictory destinations from CB-02 step 189, comment 2,
# 20261219-213911-6d723855fd8b.html (only test fixture data).
BAD_DESTINATIONS = ((55.5,0,0),(55.5,14,0),(55.5,28,0),(43,40,0),(55.5,40,0))
CAPTURED_REASON = "Advance towards closest reachable target; no immediate contact reachable for melee attack"


@pytest.fixture(scope="module")
def reviewed():
    query, base, config = inputs()
    config = approved(config)
    _, results = prepare_reviewed_battles(query, config)
    fixtures = prepare_playable_fixtures(query, config, tuple(r.fixture for r in results))
    base.closed = True
    return fixtures


def setup(fixture, transport, faces=(6,3)):
    dice = FixedRollSource((*faces, *([1]*40)))
    svc = CombatSessionService(whole_party=True, party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(), roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,), require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierDouble())
    return svc, dice


def positions(engine):
    return {n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in engine.spatial_provider.snapshot().nodes}


def test_capture_189_binds_all_five_to_calculated_target_paths(reviewed):
    fixture = next(f for f in reviewed if f.source_id=="S16")
    foes = tuple(a.encounter_actor_id for a in fixture.definition.opposing_forces[0].side.members)
    raw = [MovementOrder(i,"ATTACK_MELEE","shortsword",t,"AGENT",None,None,approach=True)
           for i,t in zip(foes[:3],("alho","alho","evro"))]
    raw += [MovementOrder(i,"ATTACK_MELEE","shortsword","alho","AGENT",None,None,
                         MoveIntent(i,dest),tactical_reason=CAPTURED_REASON)
            for i,dest in zip(foes[3:],BAD_DESTINATIONS)]
    transport=Transport([movement_plan(*raw)])
    svc,dice=setup(fixture,transport)
    active=svc._fresh_encounter("combat-007-capture",fixture.fixture_id)
    e=active.engine
    before=positions(e)
    ctx=plan_context(e,foes,human=False,bundles=active.round_bundles)
    paths={r["actor_id"]:next(a for a in r["movement"]["approach_options"]
                            if a["target_id"]==raw[j].target_id)
           for j,r in enumerate(ctx["actors"])}
    for i,bad in zip(foes[3:],BAD_DESTINATIONS):
        assert dist(bad,before["alho"])>dist(before[i],before["alho"])
    result=ask_plan(transport.agent(),e,text="",required=foes,human=False,
                    active_combat=True,bundles=active.round_bundles)
    assert result.status=="PLAN" and len(transport.calls)==1
    for accepted,original in zip(result.orders,raw):
        assert accepted.action==original.action and accepted.weapon_ref==original.weapon_ref
        assert accepted.target_id==original.target_id and accepted.approach
        assert accepted.movement.approach_target==original.target_id
        assert accepted.movement.destination==tuple(paths[accepted.actor_id]["destination"])
    assert positions(e)==before and dice.cursor==0
    packet=transport.calls[0]
    assert packet["text"]["format"]["schema"]==INDEPENDENT_MOVEMENT_SCHEMA
    for row in json.loads(packet["input"])["actors"]:
        assert "reposition_options" not in row["movement"]
        assert "alternative_reposition_options" in row["movement"]


@pytest.mark.parametrize("source",["S16","S25","reference"])
@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
def test_mixed_distance_ordinary_attack_commits_toward_target(reviewed,source,faces):
    fixture=next(f for f in reviewed if
                 (f.fixture_id==MOVEMENT_FIXTURE_ID if source=="reference" else f.source_id==source
                  and f.fixture_id!=MOVEMENT_FIXTURE_ID))
    humans=movement_plan(managed_order("alho"),managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    transport=Transport([])
    svc,dice=setup(fixture,transport,faces)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        active=svc._sessions["s1"]
        e=active.engine
        before=positions(e)
        foes=tuple(a.encounter_actor_id for a in fixture.definition.opposing_forces[0].side.members)
        context=plan_context(e,foes,human=False,bundles=active.round_bundles)
        proposals=[]
        for row in context["actors"]:
            ident=row["actor_id"]
            opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
            # Pick Alho for this oracle, not for production tactical decisions.
            target="alho"
            alternative=row["movement"]["reposition_options"]
            if alternative:
                proposals.append(MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],target,
                    "AGENT",None,None,MoveIntent(ident,tuple(alternative[0]["destination"])),
                    tactical_reason=CAPTURED_REASON))
            else:
                # Even a model omitting approach=true cannot turn an ordinary
                # distant target into a stationary, non-engaging attack.
                proposals.append(MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],target,
                    "AGENT",None,None))
        transport.responses.extend([humans,ally,movement_plan(*proposals)])
        reply=declare(client,view,"Alho and Sho hold position.",ident="combat-007-"+source)
        assert reply["combat"]["current_round"]==2,reply
        assert not e._blocked_reason
        moves=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED" and x.actor_id in foes]
        assert moves and any(x.details["actual_feet"]>0 for x in moves)
        for event in moves:
            # Actual geometry can truncate progress for occupied paths; no
            # ordinary movement may increase separation from stationary Alho.
            assert dist(event.details["destination"],before["alho"])<=dist(event.details["origin"],before["alho"])+1e-7
        assert len({x.actor_id for x in moves})==len(moves)
        assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1
        assert not any(x.kind=="ACTION_HELD" and x.actor_id in foes for x in e.journal())


def test_explicit_alternative_is_not_rewritten_and_needs_reason():
    fixture,allowance=general_battle(1,1,40,(4,2),(15,5))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    e=svc._fresh_encounter("combat-007-alt",fixture.fixture_id).engine
    row=plan_context(e,("wild-0",),human=False)["actors"][0]
    target="exp-0"
    opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
    lateral=next(o for o in row["movement"]["reposition_options"] if abs(o["destination"][1])>1)
    chosen=MovementOrder("wild-0","ATTACK_MELEE",opt["weapon_ref"],target,"AGENT",None,None,
        MoveIntent("wild-0",tuple(lateral["destination"])),tactical_reason="Flank from the side.",
        tactical_maneuver="FLANK")
    t=Transport([movement_plan(chosen)])
    actual=ask_plan(t.agent(),e,text="",required=("wild-0",),human=False)
    assert actual.orders==(chosen,)
    from dataclasses import replace
    with pytest.raises(PlanError,match="UNJUSTIFIED_TACTICAL_MANEUVER"):
        validate_order(e,replace(chosen,tactical_reason=None),allowed=("wild-0",),human=False)
    assert order_dict(chosen,movement_enabled=True)["movement"]["maneuver"]=="FLANK"
    assert bind_movement_order(e,chosen,human=False)==chosen
    # CB-01 remains a separate, unmodified player-coordinate contract.
    enum=lambda schema:schema["properties"]["orders"]["items"]["properties"]["movement"]["anyOf"][1]["properties"]["maneuver"]["enum"]
    assert "NORMAL" in enum(MOVEMENT_SCHEMA) and "FLANK" not in enum(MOVEMENT_SCHEMA)
    assert "NORMAL" not in enum(INDEPENDENT_MOVEMENT_SCHEMA) and "FLANK" in enum(INDEPENDENT_MOVEMENT_SCHEMA)
