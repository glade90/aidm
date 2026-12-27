"""DES-004.3.14: real gateway/engine/GeoGraph with controlled DM proposals."""
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.engine import CombatError
from aidm.combat.party_plan import MovementOrder, PlanError, validate_order
from aidm.combat.test.test_party_plan import start, declare, events
from aidm.combat.test.test_read_only_queries import Transport as DMTransport
from aidm.combat.test.test_sensible_intentions import reviewed, proposal, row, dm_action, update
from aidm.dm.combat_queries import validate_decision, DecisionError


def switch(quote, weapon_quote, ref="shortbow", actor="alho"):
    return {"route": "WEAPON_SWITCH", "answer": None, "evidence": [], "statistic_refs": [],
            "intent_updates": [], "weapon_switch": {"actor_id": actor, "weapon_ref": ref,
                "quote": quote, "weapon_quote": weapon_quote}}


def immutable_mechanics(engine, dice):
    return (engine.round_index, engine.clock_runtime.player_clock(), engine.snapshot()["hp"],
            engine.spatial_provider.snapshot(), engine.ammunition_snapshot(), dice.cursor,
            len(events(engine, "SIDE_INITIATIVE")), engine._accepted_intentions)


def detail(view, actor):
    return next(c["details"] for c in view["geoviewer"]["combatants"] if c["actor_id"] == actor)


def relationships(view, actor):
    return next(r["targets"] for r in view["geoviewer"]["relations"] if r["actor_id"] == actor)


def test_immediate_switch_refresh_zero_time_preserve_other_order_then_persist():
    target = "b1-s25-goblin-01"
    shoot = "Alho attacks Goblin 1."
    back = "Alho switches back to her Flail"
    words = "Alho switches to her Shortbow"
    hold = row("sho-rembo",None,action="HOLD",approach=False)
    dm = DMTransport([
        dm_action(update("sho-rembo","Sho-Rembo holds.")),
        switch(words, "Shortbow"),
        switch(back, "Flail", "flail"),
        switch(words, "Shortbow"),
        dm_action(update("alho",shoot,ordinary=True,target=target)),
    ])
    app,svc,f,planning,dice,mods = reviewed([
        proposal(hold,status="CLARIFY",focus="alho",message="What will Alho do?"),
        proposal(),
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,"Sho-Rembo holds.",ident="sho"); v=r["combat"]
        assert a.round_draft == (hold,)
        before=immutable_mechanics(e,dice)
        positions=[c["position"] for c in v["geoviewer"]["combatants"]]
        relations=relationships(v,"alho")
        assert detail(v,"alho")["weapon"]=="Flail"
        old=v
        r=declare(client,v,words,ident="bow"); v=r["combat"]
        assert r["status"]=="NEEDS_PLAYER_INPUT", r
        assert v["phase_label"]=="PRE_INITIATIVE" and v["state_version"]>old["state_version"]
        assert e._wielded_refs["alho"]=="shortbow"
        assert detail(v,"alho")["weapon"]=="Shortbow"
        assert relationships(v,"alho")!=relations
        assert [c["position"] for c in v["geoviewer"]["combatants"]]==positions
        assert immutable_mechanics(e,dice)==before and a.round_draft==(hold,)
        assert len(planning.calls)==len(mods)==1
        schema=dm.calls[1]["text"]["format"]["schema"]
        assert "WEAPON_SWITCH" in schema["properties"]["route"]["enum"]
        assert "weapon_switch" in schema["required"]
        facts=json.loads(dm.calls[1]["input"])["facts"]
        assert "STANDALONE IMMEDIATE WEAPON SWITCH" in facts["weapon_switch_context"]["contract"]
        assert declare(client,old,words,ident="stale")["status"]=="BLOCKED"
        assert immutable_mechanics(e,dice)==before
        r=declare(client,v,back,ident="flail"); v=r["combat"]
        assert e._wielded_refs["alho"]=="flail" and detail(v,"alho")["weapon"]=="Flail"
        assert relationships(v,"alho")==relations and immutable_mechanics(e,dice)==before
        r=declare(client,v,words,ident="bow-again"); v=r["combat"]
        assert immutable_mechanics(e,dice)==before and a.round_draft==(hold,)
        assert len(events(e,"WEAPON_EQUIPPED"))==3
        # A plain attack uses the already selected weapon, with no new weapon grant.
        dice.values=[6,3]
        r=declare(client,v,shoot,ident="attack")
        assert r["combat"]["current_round"]==2,r
        assert e._wielded_refs["alho"]=="shortbow"
        assert a.round_history[-1][1][0].weapon_ref=="shortbow"
        assert len(events(e,"SIDE_INITIATIVE"))==1
        assert detail(r["combat"],"alho")["weapon"]=="Shortbow"


def test_switch_invalidates_only_incompatible_actor_draft():
    target="b1-s25-goblin-01"
    words="Alho switches to her Shortbow"
    dm=DMTransport([dm_action(update("alho","Alho attacks Goblin 1.",ordinary=True,target=target)),
                    switch(words,"Shortbow")])
    app,svc,f,planning,dice,mods=reviewed([
        proposal(row("alho",target),status="CLARIFY",focus="sho-rembo",message="What will Sho do?")
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,"Alho attacks Goblin 1.",ident="attack-draft")
        assert len(a.round_draft)==1 and a.round_draft[0].weapon_ref=="flail"
        before=immutable_mechanics(e,dice)
        r=declare(client,r["combat"],words,ident="switch")
        assert r["status"]=="NEEDS_PLAYER_INPUT" and "clarification" in r["message"]
        assert a.round_draft==() and a.round_focus=="alho"
        assert e._wielded_refs["alho"]=="shortbow"
        assert immutable_mechanics(e,dice)==before and len(planning.calls)==1


@pytest.mark.parametrize("proposal_data,utterance",[
    (switch("Alho switches to her Longbow","Longbow","longbow"),"Alho switches to her Longbow"),
    (switch("Evro switches to his Longsword","Longsword","longsword","evro"),"Evro switches to his Longsword"),
    (switch("Sho-Rembo switches to her Shortbow","Shortbow"),"Sho-Rembo switches to her Shortbow"),
    (switch("Alho switches to her Flail","Flail","shortbow"),"Alho switches to her Flail"),
    (switch("Alho switches to her shield","shield","ordinary-shield"),"Alho switches to her shield"),
    (switch("Alho switches to her mystery weapon","mystery weapon",None),"Alho switches to her mystery weapon"),
])
def test_invalid_or_unauthorised_switch_no_state_change(proposal_data,utterance):
    dm=DMTransport([proposal_data])
    app,svc,f,planning,dice,mods=reviewed([],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=(immutable_mechanics(e,dice),e.snapshot(),e.journal(),dict(e._wielded_refs),a.round_draft)
        r=declare(client,v,utterance,ident="refused")
        assert r["status"]=="NEEDS_PLAYER_INPUT" and "No equipment" in r["message"]
        assert (immutable_mechanics(e,dice),e.snapshot(),e.journal(),dict(e._wielded_refs),a.round_draft)==before
        assert r["combat"]["next_decision"]==v["next_decision"] and not planning.calls


def test_route_shape_and_boundary_and_melee_restriction():
    text="Alho switches to her Shortbow"
    result=switch(text,"Shortbow")
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(result),{})
    with pytest.raises(DecisionError):
        validate_decision(json.dumps({**result,"intent_updates":[{}]}),{"weapon_switch_context":{}})
    dm=DMTransport([dm_action(update("alho","Alho attacks Goblin 1.",ordinary=True,target="b1-s25-goblin-01"),
                              update("sho-rembo","Sho holds."))])
    hold=row("sho-rembo",None,action="HOLD",approach=False)
    app,svc,f,planning,dice,mods=reviewed([proposal(hold)],dm)
    with TestClient(app) as client:
        v=start(client,f); e=svc._sessions["s1"].engine
        dice.values=[6,3]
        r=declare(client,v,"Alho attacks Goblin 1. Sho holds.",ident="approach")
        assert r["combat"]["current_round"]==2,r
        assert e._engaged("alho")
        e.equip_player_weapon(actor_id="alho",weapon_ref="shortbow")
        close_targets=[t for t in e._actors if e._actors[t].side_id != e._party
                       and e._melee_contact("alho",t)]
        assert close_targets
        attempt=MovementOrder("alho","ATTACK_MISSILE","shortbow",close_targets[0],"EXPLICIT",None,None)
        with pytest.raises(PlanError):
            validate_order(e,attempt,allowed=("alho",))
        before=dict(e._wielded_refs),e.version,e.journal()
        # Guard the actual active-resolution boundary without advancing dice.
        e._round_started=True
        try:
            with pytest.raises(CombatError):
                e.equip_player_weapon(actor_id="alho",weapon_ref="flail")
            assert (dict(e._wielded_refs),e.version,e.journal())==before
        finally:
            e._round_started=False
