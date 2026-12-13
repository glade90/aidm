"""DES-006.5 real Meta -> CombatAgent -> Engine -> condition/clock integration.

Explicit synthetic hit rules, not Mentzer poison/Sleep. All rolls are real
deterministic Engine calculations; the model transport is scripted in CI.
"""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient
from braider import ContextItem, ModelTarget

from aidm.combat.condition_bridge import VerifiedConditionEffect
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.conditions import ConditionStatus
from aidm.combat.dice import FixedRollSource
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger, WIN_FACES, start, act, log, reset
from aidm.config import load_config
from aidm.timekeeping.clock import (
    GameClock, ClockEventAuthority, ClockCommand, ClockExplorationTurnCompleted,
    MENTZER_BASIC_1983,
)
from aidm.web import create_chat_app


class SyntheticHitRules:
    """Only test-authored rules decide whether a committed hit has an effect."""
    def __init__(self, enabled=True, wrong_target=False, initial_game_seconds=0):
        self.initial_game_seconds = initial_game_seconds
        self.enabled = enabled
        self.wrong_target = wrong_target
        self.events = []

    def effect_for_hit(self,event,clock):
        self.events.append(event)
        assert event.kind == "MELEE_RESOLVED" and event.details["hit"] is True
        if not self.enabled or event.round_index != 1:
            return None
        if event.actor_id == "alho":
            code,deadline = "POISONED",10
        elif event.actor_id == "orc-01":
            code,deadline = "NAUSEATED",20
        else:
            return None
        eid = f"{event.encounter_id}:event:{event.seq}"
        return VerifiedConditionEffect(
            eid, "sho-rembo" if self.wrong_target else event.details["target_id"],
            code,"APPLY",eid+":instance","test.synthetic.hit-rule","test.synthetic.profile",
            source_actor_id=event.actor_id, applied_at_game_seconds=clock.elapsed_game_seconds,
            expiry_at_game_seconds=self.initial_game_seconds+deadline,rule_verified=True)


class Model:
    def __init__(self, mode="correct"):
        self.mode = mode
        self.calls = []

    def invoke(self,*,model_target,instructions,input_text,approved_context):
        task = json.loads(input_text)
        trusted = json.loads(approved_context[ContextItem.TASK_CONTEXT])
        self.calls.append((task,trusted))
        if task["task"] == "INTENT":
            return json.dumps({"kind":"ATTACK_MELEE","target_id":"orc-01"})
        if task["task"] == "CONDITION_PROPOSAL":
            candidate = dict(trusted["player_visible_state"]["verified_candidate"])
            if self.mode == "wrong":
                candidate["condition_code"] = "ASLEEP"
            if self.mode == "malformed":
                candidate["duration"] = 10000
            return json.dumps(candidate)
        assert task["task"] == "NARRATE"
        return json.dumps({"narration":"The verified combat continues."})


def make_app(*, faces, enabled=True, mode="correct",wrong_target=False, policy=None, prototype=None, conversation_agent=None, initial_game_seconds=0):
    clock_authority = ClockEventAuthority()
    clock = GameClock.create_clock("campaign-0065",MENTZER_BASIC_1983,clock_authority,
                                   initial_game_seconds=initial_game_seconds)
    rules = SyntheticHitRules(enabled,wrong_target,initial_game_seconds)
    model = Model(mode)
    agent = policy if policy is not None else CombatRoundAgent(runtime=model,model_target=ModelTarget("fake","scripted"))
    runtimes = []
    dice = FixedRollSource(faces)

    def factory(definition,policy):
        assert policy is agent
        runtime = CombatConditionRuntime(definition,clock=clock,
            clock_authority=clock_authority,rules=rules,proposal_policy=policy)
        runtimes.append(runtime)
        return runtime

    service = CombatSessionService(roll_source_factory=lambda:dice,
        intent_policy=agent,condition_runtime_factory=factory,prototype_encounter=prototype,
        conversation_agent=conversation_agent)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"},
        dotenv_path="/unavailable/.env"),logger=FakeLogger(),
        combat_session_handler=service)
    return app,service,runtimes,clock,clock_authority,dice,model,rules


def test_http_condition_proposal_and_round_expiry_before_next_turn():
    # R1: Alho hit, Evro miss, Sho holds, Orc1 hit, Orc2/3 miss.
    # R2: both humans hold, retainer and all monsters miss.
    faces = (6,2,20,1,1,20,1,1,1,6,2,1,1,1,1,6,2)
    app,service,runtimes,clock,_,dice,model,rules = make_app(faces=faces)
    with TestClient(app) as client:
        initial = start(client)["combat"]
        r1 = act(client,initial,"I strike Orc 1",action_id="verified-hit")
        view = r1["combat"]
        runtime = runtimes[0]
        engine = service._sessions["s1"].engine
        assert engine.condition_runtime is runtime
        assert clock.read_clock().elapsed_game_seconds == 0
        assert runtime.conditions.get_active("orc-01").active[0].code == "POISONED"
        assert runtime.conditions.get_active("evro").active == ()
        assert "Orc 1 gains POISONED status" in r1["message"]
        assert "test.synthetic.hit-rule" not in str(r1)
        assert "private_original_player_text" not in str(r1)
        assert view["next_decision"]["actor_id"] == "sho-rembo"
        assert dice.cursor == 5
        v2 = act(client,view,"HOLD",action_id="finish-round-one")
        assert v2["combat"]["current_round"] == 2
        assert clock.read_clock().elapsed_game_seconds == 10
        assert runtime.conditions.get_active("orc-01").instances[0].status is ConditionStatus.EXPIRED
        assert runtime.conditions.get_active("evro").active[0].code == "NAUSEATED"
        assert any(a["actor_id"]=="evro" and a["conditions"]==["NAUSEATED"]
                   for a in v2["combat"]["party_status"])
        assert "POISONED status is removed" in v2["message"]
        assert "test.synthetic.profile" not in str(v2)
        before = runtime.conditions.snapshot()
        assert log(client,v2["combat"])["combat"] is not None
        assert runtime.conditions.snapshot() == before
        assert clock.read_clock().version == 1
        v3 = act(client,v2["combat"],"HOLD",action_id="round-two-alho")
        v4 = act(client,v3["combat"],"HOLD",action_id="round-two-sho")
        assert v4["combat"]["current_round"] == 3
        assert clock.read_clock().elapsed_game_seconds == 20
        assert runtime.conditions.get_active("evro").instances[0].status is ConditionStatus.EXPIRED
        assert "NAUSEATED status is removed" in v4["message"]
        assert len([e for e in engine.journal() if e.kind=="CONDITION_TRANSITION_COMMITTED"]) == 2
        assert len([e for e in engine.journal() if e.kind=="CONDITION_EXPIRY_COMMITTED"]) == 2
        assert len([e for e in engine.journal() if e.kind=="GAMECLOCK_ADVANCED"]) == 2
        assert len([c for c in model.calls if c[0]["task"]=="CONDITION_PROPOSAL"]) == 2
        assert any(c[0]["task"]=="INTENT" for c in model.calls)
        private = [e for e in engine.journal() if e.kind=="CONDITION_TRANSITION_COMMITTED"][0]
        assert private.details["private_original_player_text"] == "I strike Orc 1"
        assert private.details["correlation_id"] == "corr-verified-hit"
        assert reset(client,v4["combat"])["status"] == "BLOCKED"
        assert clock.read_clock().version == 2


@pytest.mark.parametrize("mode,wrong_target",[("wrong",False),("malformed",False),("correct",True)])
def test_forged_or_mismatched_condition_stops_after_committed_hit(mode,wrong_target):
    app,service,runtimes,clock,_,dice,model,_ = make_app(
        faces=(6,2,20,1),mode=mode,wrong_target=wrong_target)
    with TestClient(app) as client:
        initial = start(client)["combat"]
        result = act(client,initial,"Orc 1",action_id="unsafe-condition")
        engine = service._sessions["s1"].engine
        assert result["status"] == "NEEDS_RULING"
        assert result["combat"]["next_decision"] is None
        assert runtimes[0].conditions.get_active("orc-01").active == ()
        assert engine.snapshot()["hp"]["orc-01"] < 6  # real attack is NOT rolled back
        assert dice.cursor == 4 and clock.read_clock().version == 0
        assert any(e.kind=="CONDITION_INTEGRATION_BLOCKED" for e in engine.journal())
        assert "test.synthetic.hit-rule" not in str(result)
        again = act(client,initial,"Orc 1",action_id="unsafe-retry")
        assert again["status"] == "NEEDS_RULING" and dice.cursor == 4


def test_miss_never_calls_rule_provider_or_model_condition_proposal():
    app,_,runtimes,clock,_,dice,model,rules = make_app(faces=(6,2,1,1))
    with TestClient(app) as client:
        initial = start(client)["combat"]
        response = act(client,initial,"Orc 1",action_id="miss")
        assert response["status"] == "NEEDS_PLAYER_INPUT"
        assert not rules.events
        assert not [c for c in model.calls if c[0]["task"]=="CONDITION_PROPOSAL"]
        assert runtimes[0].conditions.get_active("orc-01").active == ()
        assert dice.cursor == 4 and clock.read_clock().version == 0


def test_no_source_rule_no_status_and_normal_settlement_then_same_clock_handoff():
    app,service,runtimes,clock,authority,dice,model,_ = make_app(faces=WIN_FACES,enabled=False)
    with TestClient(app) as client:
        first = start(client)["combat"]
        v1 = act(client,first,"HOLD",action_id="end-1")["combat"]
        v2 = act(client,v1,"HOLD",action_id="end-2")["combat"]
        assert clock.read_clock().elapsed_game_seconds == 10
        done = act(client,v2,"Orc 2",action_id="end-3")
        assert done["status"] == "COMPLETED"
        assert clock.read_clock().elapsed_game_seconds == 600
        assert [r.delta_seconds for r in clock.snapshot().receipts] == [10,10,580]
        assert clock.snapshot().encounters[0].round_ids == (1,2)
        assert not [c for c in model.calls if c[0]["task"]=="CONDITION_PROPOSAL"]
        assert dice.cursor == len(WIN_FACES)
        runtime = runtimes[0]
        env = ClockCommand(clock.clock_id,"EXPEDITION","handoff-turn","verified-turn",
                           clock.read_clock().version,clock.profile.ref,"handoff")
        proof = authority.completed_turn(clock.clock_id,"verified-turn","expedition","turn1")
        receipt = clock.complete_exploration_turn(ClockExplorationTurnCompleted(
            env,"expedition","turn1",proof))
        catchup = runtime.bridge.reconcile_clock()
        assert len(catchup) == 1 and catchup[0].clock_receipt_id == receipt.receipt_id
        assert runtime.conditions.snapshot().latest_clock_seconds == 1200
        assert runtime.bridge.reconcile_clock() == ()


@pytest.mark.parametrize("tied",[False,True])
def test_hr004_first_round_terminal_counts_once_and_settles(tied):
    # Explicit weak-opponent synthetic fixture. One successful blow per foe.
    from aidm.combat.fixtures import canonical_three_vs_three
    fixture = canonical_three_vs_three().encounter
    force = fixture.opposing_forces[0]
    weak = tuple(replace(a,hp_current=1,hp_max=1) for a in force.side.members)
    definition = replace(fixture,opposing_forces=(replace(force,side=replace(force.side,members=weak)),))
    faces = (6,6,20,1,20,1,20,1,1,1,1) if tied else (6,2,20,1,20,1,20,1)
    app,service,runtimes,clock,_,dice,_,_ = make_app(faces=faces,prototype=definition)
    target = "orc-02" if tied else "orc-01"
    with TestClient(app) as client:
        first = start(client)["combat"]
        v1 = act(client,first,target,action_id="terminal-first-hit")["combat"]
        done = act(client,v1,"Orc 3",action_id="terminal-first-finish")
        assert done["status"] == "COMPLETED", done
        assert clock.read_clock().elapsed_game_seconds == 600
        assert [r.delta_seconds for r in clock.snapshot().receipts] == [10,590]
        assert clock.snapshot().encounters[0].round_ids == (1,)
        runtime = runtimes[0]
        assert runtime.conditions.get_active(target).instances[0].status is ConditionStatus.EXPIRED
        engine = service._sessions["s1"].engine
        events = engine.journal()
        if tied:
            assert next(e.seq for e in events if e.kind=="SIMULTANEOUS_EXCHANGE_COMMITTED") < next(e.seq for e in events if e.kind=="TERMINAL_ROUND_ACCOUNTED")
        accounted = [e for e in events if e.kind=="TERMINAL_ROUND_ACCOUNTED"]
        assert len(accounted)==1 and accounted[0].details["house_rule_ref"]=="HR-004-v1.0"
        assert not [e for e in events if e.kind=="ROUND_COMPLETED"]
        assert len([e for e in events if e.kind=="CONDITION_EXPIRY_COMMITTED"])==1
        before = clock.snapshot()
        log(client,done["combat"])
        assert clock.snapshot()==before
        assert runtime.after_clock_event(accounted[0]) == (None,None)
        terminal = next(e for e in events if e.kind=="ENCOUNTER_TERMINAL")
        assert runtime.after_clock_event(terminal) == (None,None)
        assert clock.snapshot()==before
        assert dice.cursor == len(faces)


def test_tied_initiative_effect_only_after_batch_commit():
    # Alho hit, Evro miss; opposing attacks miss. No status before Sho completes.
    app,service,runtimes,clock,_,_,model,_ = make_app(
        faces=(6,6,20,1,1,1,1,1,6,2))
    with TestClient(app) as client:
        initial = start(client)["combat"]
        v = act(client,initial,"Orc 1",action_id="tie-hit")["combat"]
        assert runtimes[0].conditions.get_active("orc-01").active == ()
        assert not [c for c in model.calls if c[0]["task"]=="CONDITION_PROPOSAL"]
        done = act(client,v,"HOLD",action_id="tie-commit")
        engine = service._sessions["s1"].engine
        events = engine.journal()
        batch = next(e.seq for e in events if e.kind=="SIMULTANEOUS_EXCHANGE_COMMITTED")
        status = next(e.seq for e in events if e.kind=="CONDITION_TRANSITION_COMMITTED")
        assert status > batch
        assert clock.read_clock().elapsed_game_seconds == 10
        assert done["combat"]["current_round"] == 2


def test_nonzero_shared_clock_condition_expiry():
    app,service,runtimes,clock,_,_,_,_=make_app(
        faces=(6,2,20,1,1,20,1,1,1,6,2,1,1,1,1,6,2),
        initial_game_seconds=4500)
    with TestClient(app) as client:
        initial=start(client)["combat"]
        runtime=runtimes[0]
        assert service._sessions["s1"].engine.clock_runtime is runtime
        assert initial["clock"]["elapsed_game_seconds"]==4500
        assert runtime.conditions.snapshot().latest_clock_seconds==4500
        first=act(client,initial,"Orc 1",action_id="offset-hit")["combat"]
        assert runtime.conditions.get_active("orc-01").active[0].expiry_at_game_seconds==4510
        assert first["clock"]["elapsed_game_seconds"]==4500
        second=act(client,first,"HOLD",action_id="offset-round")["combat"]
        assert second["clock"]["elapsed_game_seconds"]==4510
        assert runtime.conditions.snapshot().latest_clock_seconds==4510
        assert runtime.conditions.get_active("orc-01").instances[0].status is ConditionStatus.EXPIRED
        assert clock.read_clock().version==1 and runtime.bridge.reconcile_clock()==()
        assert reset(client,second)["status"]=="BLOCKED"


def live_demo():
    """Explicit owner-run provider-backed smoke, never part of CI."""
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    config = load_config(required_secrets=("OPENAI_API_KEY",))
    if not config.live_llm or not config.llm_model or not config.get_secret("OPENAI_API_KEY"):
        raise SystemExit("Explicit live model and configured API credential required")
    agent = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key=config.get_secret("OPENAI_API_KEY"),model=config.llm_model))
    faces = (6,2,20,1,1,20,1,1,1,6,2,1,1,1,1,6,2)
    app,_,runtimes,clock,_,_,_,_ = make_app(faces=faces,policy=agent)
    with TestClient(app) as client:
        first = start(client)["combat"]
        hit = act(client,first,"Orc 1",action_id="live-condition-1")
        if hit["status"] != "NEEDS_PLAYER_INPUT":
            print("FAIL: condition proposal or combat blocked")
            return 1
        runtime = runtimes[0]
        if not any(c.code=="POISONED" for c in runtime.conditions.get_active("orc-01").active):
            print("FAIL: no verified synthetic condition")
            return 1
        second = act(client,hit["combat"],"HOLD",action_id="live-condition-2")
        passed = (second["status"] == "NEEDS_PLAYER_INPUT"
                  and clock.read_clock().elapsed_game_seconds == 10
                  and not runtime.conditions.get_active("orc-01").active
                  and any(c.code=="NAUSEATED" for c in runtime.conditions.get_active("evro").active))
        print("PASS: genuine provider proposal, deterministic synthetic effect, verified round expiry" if passed
              else "FAIL: integrated round/expiry proof")
        return int(not passed)


if __name__ == "__main__":
    raise SystemExit(live_demo())
