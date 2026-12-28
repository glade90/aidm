"""DES-004.3.14: real gateway/engine/GeoGraph with controlled DM proposals."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from aidm.combat.engine import CombatError
from aidm.combat.party_plan import Order, PlanError, validate_order
from aidm.combat.test.test_party_plan import start, declare, events, NarrationPolicy, Transport
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService
from aidm.config import load_config
from aidm.web.app import create_chat_app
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
    # A synthetic authored close-contact fixture deliberately places the
    # missile target inside the existing minimum-range rule. Do not assume
    # that every footprint contact in the real rules is below that limit.
    fixture,_=missile_test_battle()
    definition=fixture.definition
    ground=definition.battleground
    graph=ground.spatial_snapshot
    edges=tuple(replace(edge,distance_ft=3.0,melee_eligible=True)
                if {edge.entity_a,edge.entity_b}=={"sho-rembo","orc-01"} else edge
                for edge in graph.edges)
    fixture=replace(fixture,definition=replace(definition,battleground=replace(
        ground,spatial_snapshot=replace(graph,edges=edges))))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:FixedRollSource([1]*20),
        battle_fixtures=(fixture,),missile_context_factory=missile_test_context)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=svc)
    with TestClient(app) as client:
        start(client,fixture); e=svc._sessions["s1"].engine
        assert e._melee_contact("sho-rembo","orc-01")
        e.equip_player_weapon(actor_id="sho-rembo",weapon_ref="handaxe")
        e.equip_player_weapon(actor_id="sho-rembo",weapon_ref="shortbow")
        attempt=Order("sho-rembo","ATTACK_MISSILE","shortbow","orc-01","EXPLICIT",None,None)
        with pytest.raises(PlanError):
            validate_order(e,attempt,allowed=("sho-rembo",))
        before=dict(e._wielded_refs),e.version,e.journal()
        # Guard the actual active-resolution boundary without advancing dice.
        e._round_started=True
        try:
            with pytest.raises(CombatError):
                e.equip_player_weapon(actor_id="sho-rembo",weapon_ref="handaxe")
            assert (dict(e._wielded_refs),e.version,e.journal())==before
        finally:
            e._round_started=False


def test_selected_pc_first_person_and_cross_pc_refusal():
    words="I switch to my Shortbow"
    other="Alho switches to her Flail"
    dm=DMTransport([switch(words,"Shortbow"),switch(other,"Flail","flail")])
    app,svc,f,planning,dice,mods=reviewed([],dm)
    def say(client,view,text,speaker,ident):
        d=view["next_decision"]
        return client.post("/api/turn",json={"session_id":"s1","message":text,
            "speaker_actor_id":speaker,"correlation_id":"corr-"+ident,"combat":{
                "kind":"DECLARE","encounter_id":view["encounter_id"],"actor_id":d["actor_id"],
                "decision_token":d["decision_token"],"expected_encounter_version":view["state_version"],
                "client_action_id":ident,"log_since_sequence":view["log_next_cursor"]}}).json()
    with TestClient(app) as client:
        v=start(client,f); e=svc._sessions["s1"].engine
        before=immutable_mechanics(e,dice)
        r=say(client,v,words,"alho","selected")
        assert r["status"]=="NEEDS_PLAYER_INPUT" and detail(r["combat"],"alho")["weapon"]=="Shortbow"
        assert immutable_mechanics(e,dice)==before and not planning.calls
        schema=dm.calls[0]["text"]["format"]["schema"]
        assert {"npc_order","reply_actor_id","weapon_switch"} <= set(schema["required"])
        saved=e.snapshot(),e.journal()
        r=say(client,r["combat"],other,"sho-rembo","cross-pc")
        assert "No equipment" in r["message"] and e._wielded_refs["alho"]=="shortbow"
        assert (e.snapshot(),e.journal())==saved and not planning.calls


def misrouted_switch(words, weapon="Shortbow", ref="shortbow"):
    """COMBAT-014: the actual DM-01 response form from ESTER's failed UAT."""
    return {**dm_action(update("alho", words, weapon=ref, weapon_quote=weapon)),
            "statistic_refs": [], "weapon_switch": None}


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_combat014_misrouted_equip_repairs_or_refuses_before_cb01(repair_succeeds):
    words = "Alho switches to her Shortbow"
    back = "Alho switches to her Flail"
    hold = row("sho-rembo", None, action="HOLD", approach=False)
    wrong = misrouted_switch(words)
    dm = DMTransport([dm_action(update("sho-rembo", "Hold position.")), wrong,
        *([switch(words, "Shortbow"), misrouted_switch(back, "Flail", "flail"),
           switch(back, "Flail", "flail")] if repair_succeeds else [wrong, wrong])])
    app, svc, f, planning, dice, mods = reviewed([
        proposal(hold)
    ], dm)

    def say(client, view, utterance, speaker, ident):
        d = view["next_decision"]
        return client.post("/api/turn", json={"session_id": "s1", "message": utterance,
            "speaker_actor_id": speaker, "correlation_id": "corr-" + ident, "combat": {
                "kind": "DECLARE", "encounter_id": view["encounter_id"], "actor_id": d["actor_id"],
                "decision_token": d["decision_token"], "expected_encounter_version": view["state_version"],
                "client_action_id": ident, "log_since_sequence": view["log_next_cursor"]}}).json()

    with TestClient(app) as client:
        v = start(client, f)
        a = svc._sessions["s1"]
        e = a.engine
        v = say(client, v, "Hold position.", "sho-rembo", "hold")["combat"]
        assert a.round_draft == (hold,)
        before = immutable_mechanics(e, dice)
        old = v
        initial_relations = relationships(v, "alho")
        assert detail(v, "alho")["weapon"] == "Flail"
        r = say(client, v, words, None, "bow")
        v = r["combat"]
        assert r["status"] == "NEEDS_PLAYER_INPUT"
        assert len(planning.calls) == 1 and a.round_draft == (hold,)
        assert immutable_mechanics(e, dice) == before
        assert "WEAPON_CHOICE_DISPOSITION_REQUIRED" in json.dumps(dm.calls[2])
        if repair_succeeds:
            assert detail(v, "alho")["weapon"] == "Shortbow"
            assert e._wielded_refs["alho"] == "shortbow"
            assert v["state_version"] > old["state_version"]
            assert relationships(v, "alho") != initial_relations
            r = say(client, v, back, None, "flail")
            assert e._wielded_refs["alho"] == "flail"
            assert detail(r["combat"], "alho")["weapon"] == "Flail"
            assert relationships(r["combat"], "alho") == initial_relations
            assert len(events(e, "WEAPON_EQUIPPED")) == 2
        else:
            assert "No action was taken" in r["message"]
            assert detail(v, "alho")["weapon"] == "Flail"
            assert v["state_version"] == old["state_version"]
            assert relationships(v, "alho") == initial_relations
            assert not events(e, "WEAPON_EQUIPPED")
        assert len(planning.calls) == 1 and a.round_draft == (hold,)
        assert immutable_mechanics(e, dice) == before
