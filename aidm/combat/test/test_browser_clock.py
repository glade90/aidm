"""DES-017.2.2: real HTTP combat and clock, no paid provider."""
from dataclasses import replace
import pytest
from fastapi.testclient import TestClient
from aidm.combat.test.test_combat_session import make_app, start, act, log, reset, FakeLogger
from aidm.combat.test.test_party_plan import make, plan, ALHO, SHO, declare, start as start_plan, Transport as PlanTransport, NarrationPolicy
from aidm.combat.test.test_read_only_queries import Transport, reply
from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context
from aidm.combat.session import CombatSessionService
from aidm.combat.dice import FixedRollSource
from aidm.config import load_config
from aidm.web.app import create_chat_app
from aidm.meta.turn import CombatClockView
from aidm.timekeeping.clock import GameClock, ClockEventAuthority, MENTZER_BASIC_1983, ClockError
from aidm.timekeeping.test.test_clock import round_complete, settle


def check(view, start, seconds, rounds, version):
    assert view["clock"] == {
        "elapsed_game_seconds": start+seconds,
        "encounter_initial_game_seconds": start,
        "completed_combat_rounds": rounds,
        "clock_version": version,
    }


def test_normal_browser_rounds_terminal_replay_reset_and_isolation():
    app,service,_=make_app()
    with TestClient(app) as client:
        v=start(client)["combat"]
        check(v,4500,0,0,0)
        engine=service._sessions["s1"].engine
        clock=engine.clock_runtime.clock
        assert not clock.snapshot().receipts and engine.condition_runtime is None
        other=start(client,session="s2")["combat"]
        check(other,4500,0,0,0)
        assert service._sessions["s2"].engine.clock_runtime.clock is not clock
        v1=act(client,v,"HOLD",action_id="clock1")["combat"]
        check(v1,4500,0,0,0)
        v2=act(client,v1,"HOLD",action_id="clock2")["combat"]
        check(v2,4500,10,1,1)
        before=clock.snapshot()
        act(client,v1,"HOLD",action_id="clock2")
        check(log(client,v2)["combat"],4500,10,1,1)
        assert clock.snapshot()==before
        done=act(client,v2,"Orc 2",action_id="clock3")["combat"]
        assert done["terminal"]
        check(done,4500,600,2,3)
        assert [r.delta_seconds for r in clock.snapshot().receipts]==[10,10,580]
        check(log(client,other,session="s2")["combat"],4500,0,0,0)
        fresh=reset(client,done)["combat"]
        check(fresh,4500,0,0,0)
        assert fresh["encounter_id"]!=done["encounter_id"]
        assert clock.read_clock().elapsed_game_seconds==5100


def test_fixture_switch_and_server_only_projection():
    first,_=missile_test_battle()
    second,_=missile_test_battle(extended=True)
    service=CombatSessionService(battle_fixtures=(first,second),
        roll_source_factory=lambda:FixedRollSource([6,2]),whole_party=True,
        party_plan_agent=PlanTransport([]).agent(),intent_policy=NarrationPolicy(),
        missile_context_factory=missile_test_context)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        v=client.post("/api/turn",json={"session_id":"s1","combat":{
            "kind":"START","fixture_id":first.fixture_id}}).json()["combat"]
        check(v,7200,0,0,0)
        fresh=client.post("/api/turn",json={"session_id":"s1","combat":{
            "kind":"RESET","encounter_id":v["encounter_id"],"fixture_id":second.fixture_id}}).json()["combat"]
        check(fresh,9000,0,0,0)
        forged=client.post("/api/turn",json={"session_id":"s2","combat":{
            "kind":"START","fixture_id":first.fixture_id,"elapsed_game_seconds":1}})
        assert forged.status_code==422
        assert "s2" not in service._sessions
    for n in (0,-1,True,1.5):
        with pytest.raises(ValueError):
            replace(first,initial_game_seconds=n)


def test_whole_party_clarification_does_not_tick():
    app,service,_,source,_,_=make([plan(ALHO,status="CLARIFY",focus="sho-rembo",message="Sho?"),
                                   plan(ALHO,SHO)])
    with TestClient(app) as client:
        v=start_plan(client)
        check(v,4500,0,0,0)
        pending=declare(client,v,"Alho attacks Orc 1")["combat"]
        check(pending,4500,0,0,0)
        assert source.cursor==0
        check(log(client,pending)["combat"],4500,0,0,0)
        done=declare(client,pending,"Sho attacks Orc 2",ident="clock-finish")["combat"]
        check(done,4500,10,1,1)


def test_informational_read_does_not_tick():
    transport=Transport([reply("INFORMATION","Evro is alive.",["actor:evro"])])
    app,service,_=make_app(conversation_agent=transport.agent())
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=service._sessions["s1"].engine.clock_runtime.clock.snapshot()
        answered=act(client,v,"Is Evro alive?",action_id="question")
        check(answered["combat"],4500,0,0,0)
        assert service._sessions["s1"].engine.clock_runtime.clock.snapshot()==before


def test_nonzero_clock_snapshot_restore_and_relative_settlement():
    authority=ClockEventAuthority()
    clock=GameClock.create_clock("test",MENTZER_BASIC_1983,authority,initial_game_seconds=7200)
    before=clock.snapshot()
    assert before.initial_game_seconds==7200 and before.version==0 and not before.receipts
    assert GameClock.restore(before,authority).snapshot()==before
    for n in range(1,3):
        clock.complete_combat_round(round_complete(clock,authority,n))
    clock.settle_combat(settle(clock,authority))
    assert clock.read_clock().elapsed_game_seconds==7800
    assert GameClock.restore(clock.snapshot(),authority).snapshot()==clock.snapshot()
    with pytest.raises(ClockError):
        GameClock.restore(replace(clock.snapshot(),initial_game_seconds=0),authority)
    with pytest.raises(ClockError):
        GameClock.create_clock("test",MENTZER_BASIC_1983,authority,initial_game_seconds=-1)
    with pytest.raises(ValueError):
        CombatClockView(elapsed_game_seconds=0,encounter_initial_game_seconds=1,
                        completed_combat_rounds=0,clock_version=0)
