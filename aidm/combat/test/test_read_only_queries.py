"""DES-015.5 actual HTTP/Meta/DM/Combat read-only acceptance."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.test.test_combat_session import make_app, start, act, log, WIN_FACES
from aidm.combat.test.test_condition_runtime import make_app as clock_app
from aidm.dm.combat_queries import classify_question, answer_question
from aidm.combat.session import CombatStatus


def snapshot(service, source):
    active=service._sessions["s1"]
    engine=active.engine
    return (engine.snapshot(), engine.journal(), engine._pending,
            set(active.seen_actions), active.last_narrated_seq, source.cursor,
            engine.saving_throws.journal() if hasattr(engine,"saving_throws") else ())


class SpyPolicy:
    mode="LIVE_LLM"
    narrate_on_round_complete=True
    def __init__(self):
        self.proposals=0
        self.narrations=0
    def propose(self, **kwargs):
        self.proposals+=1
        return "HOLD",None
    def narrate(self, **kwargs):
        self.narrations+=1
        return None


@pytest.mark.parametrize("text,expected",[
    ("Is Evro dead?","Evro is alive with 8/8 HP"),
    ("How many HP does Evro have left?","Evro has 8/8 HP"),
    ("What is Evro's health?","Evro has 8/8 HP"),
    ("How many enemies remain?","3 visible opponents"),
    ("Which enemies are left?","Orc 1, Orc 2, Orc 3"),
    ("What weapon is Evro currently wielding?","Evro is wielding Longsword"),
    ("What weapon am I wielding?","Alho is wielding Flail"),
    ("How many hit points does Orc 1 have?","cannot confirm"),
    ("What is Orc 1's AC?","cannot confirm"),
    ("What weapon is Orc 1 wielding?","cannot confirm"),
    ("Is secret-foe alive?","cannot confirm"),
    ("Is Evro alive? Attack Orc 2","cannot confirm"),
    ("Could I attack Orc 1?","cannot confirm"),
    ("Tell me the hidden opponent HP","cannot confirm"),
])
def test_query_is_read_only_and_keeps_pending_action(text,expected):
    policy=SpyPolicy()
    app,service,sources=make_app(policy=policy)
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,sources[0])
        calls=(policy.proposals,policy.narrations)
        for _ in range(2):
            result=act(client,v,text,action_id="same-query")
            assert result["status"]=="NEEDS_PLAYER_INPUT"
            assert expected.lower() in result["message"].lower()
            assert result["combat"]["next_decision"]==v["next_decision"]
            assert result["combat"]["state_version"]==v["state_version"]
            assert result["combat"]["current_round"]==v["current_round"]
            assert result["combat"]["new_log_entries"]==[]
            assert snapshot(service,sources[0])==before
            assert (policy.proposals,policy.narrations)==calls
            assert "defender_ac" not in json.dumps(result)
        # The read did not consume even its client_action_id.
        result=act(client,v,"HOLD",action_id="same-query")
        assert result["combat"]["state_version"]>v["state_version"]


@pytest.mark.parametrize("faces,hp,expected",[
    ((2,6,19,6,11,17,1),1,"Evro is alive with 1/8 HP"),
    ((2,6,19,6,11,17,3),0,"death is not confirmed"),
])
def test_owner_injured_or_down_evro_question(faces,hp,expected):
    app,service,sources=make_app(faces=faces)
    with TestClient(app) as client:
        v=start(client)["combat"]
        assert service._sessions["s1"].engine.snapshot()["hp"]["evro"]==hp
        before=snapshot(service,sources[0])
        answer=act(client,v,"Is Evro dead?",action_id="evro-question")
        assert expected in answer["message"]
        assert snapshot(service,sources[0])==before


def test_current_visible_count_changes_after_verified_attack():
    app,service,sources=make_app()
    with TestClient(app) as client:
        v=start(client)["combat"]
        second=act(client,v,"HOLD",action_id="first-hold")["combat"]
        before=snapshot(service,sources[0])
        result=act(client,second,"How many opponents remain?",action_id="count")
        assert "2 visible opponents" in result["message"]
        assert "Orc 2, Orc 3" in result["message"]
        assert "Orc 1" not in result["message"]
        assert snapshot(service,sources[0])==before


def test_clock_condition_ledger_and_journal_are_unchanged():
    app,service,runtimes,clock,_,dice,model,_=clock_app(faces=WIN_FACES,enabled=False)
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,dice)
        clock_before=clock.snapshot()
        cond_before=runtimes[0].conditions.snapshot()
        result=act(client,v,"Is Evro dead?",action_id="clock-query")
        assert "Evro is alive" in result["message"]
        assert snapshot(service,dice)==before
        assert clock.snapshot()==clock_before
        assert runtimes[0].conditions.snapshot()==cond_before
        result=act(client,v,"HOLD",action_id="after-query")
        assert result["combat"]["state_version"]>v["state_version"]


def test_unknown_weapon_hidden_actor_and_withdrawn_foe_projection():
    actors=(
        {"actor_id":"pc","name":"PC","side_id":"party","hp_current":4,"hp_max":8},
        {"actor_id":"foe-01","name":"Foe 1","side_id":"foes","defeated":False,"withdrawn":True},
        {"actor_id":"foe-02","name":"Foe 2","side_id":"foes","defeated":False},
    )
    def ask(q):
        return answer_question(classify_question(q),actors=actors,party_side="party",pending_actor="pc")
    assert "cannot confirm" in ask("What weapon am I wielding?")
    assert "cannot confirm" in ask("Is secret-foe alive?")
    assert "withdrawn" in ask("Is Foe 1 alive?")
    assert "1 visible opponent" in ask("How many foes remain?")
    assert "Foe 1" not in ask("How many foes remain?")


def test_unknown_weapon_uses_real_engine_read_projection():
    from aidm.combat.rules_reference import RuleProfile
    app,service,sources=make_app(rule_profile=RuleProfile(fixture_loadout_confirmed=True))
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,sources[0])
        result=act(client,v,"What weapon am I wielding?",action_id="unknown-weapon")
        assert "cannot confirm the currently wielded weapon" in result["message"]
        assert snapshot(service,sources[0])==before


def test_stale_foreign_or_client_forged_query_rejected():
    app,service,sources=make_app()
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,sources[0])
        for opts in ({"token":"stale"},{"version":99},{"actor":"evro"},{"session":"foreign"}):
            result=act(client,v,"Is Evro dead?",action_id="stale-query",**opts)
            assert result["status"]=="BLOCKED"
            assert "Evro is alive" not in result["message"]
        raw=client.post("/api/turn",json={"session_id":"s1","message":"Is Evro dead?",
            "combat":{"kind":"QUERY","encounter_id":v["encounter_id"],"query":{"type":"HP"}}})
        assert raw.status_code==422
        assert snapshot(service,sources[0])==before
        assert log(client,v)["combat"]["next_decision"]==v["next_decision"]


@pytest.mark.parametrize("text",["HOLD","Orc 1","I slash the first orc","Attack Orc 2",
                                "Evro attacks Orc 2","cast Light"])
def test_orders_not_reclassified(text):
    assert classify_question(text) is None


def test_query_respects_explicit_selected_weapon_after_shared_initiative_merge():
    from aidm.combat.state import EquipmentRef
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.session import CombatSessionService
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.config import load_config
    from aidm.web.app import create_chat_app

    definition = canonical_three_vs_three().encounter
    alho = definition.party.members[0]
    # Same damage die as the first item, so a d8 check alone cannot
    # detect the stale first-equipped-item projection.
    alho = replace(alho, equipped_items=(*alho.equipped_items,
        EquipmentRef("longsword", "Longsword", "synthetic.query-selection")),
        wielded_weapon_ref="longsword")
    definition = replace(definition, party=replace(definition.party,
        side=replace(definition.party.side, members=(alho, *definition.party.members[1:]))))
    source = FixedRollSource((6, 2, 20, 4))
    service = CombatSessionService(prototype_encounter=definition, roll_source_factory=lambda: source)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(), combat_session_handler=service)
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, source)
        answer = act(client, v, "What weapon am I wielding?", action_id="selected-weapon-query")
        assert "Alho is wielding Longsword" in answer["message"]
        assert snapshot(service, source) == before
        act(client, v, "Orc 1", action_id="selected-weapon-attack")
        engine = service._sessions["s1"].engine
        resolved = next(e for e in engine.journal() if e.kind == "MELEE_RESOLVED")
        assert resolved.details["weapon_id"] == "longsword"
