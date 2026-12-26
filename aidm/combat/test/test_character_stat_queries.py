"""DES-015.5.2: actual scoped DM transport/HTTP boundaries with SQL doubles.

S20 fixture approval/data are mocked; this is developer regression, not live BON UAT.
"""
from dataclasses import replace
from types import SimpleNamespace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.b1_live import prepare_reviewed_battles, reviewed_reference_config
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService
from aidm.combat.state import ScenarioOverride
from aidm.combat.test.test_combat_session import FakeLogger, act
from aidm.combat.test.test_party_plan import Transport as PlanTransport, start, declare, state
from aidm.combat.test.test_read_only_queries import Transport, inputs, reply, snapshot
from aidm.config import load_config
from aidm.dm.combat_queries import facts_for, validate_decision, DecisionError
from aidm.test.test_b1_live import setup
from aidm.test.test_pequod_combat_rules import Reader
from aidm.web.app import create_chat_app


def build(*, whole_party):
    original, config = setup()
    query = Reader(original)
    _, results = prepare_reviewed_battles(query, reviewed_reference_config(config))
    fixture = next(r.fixture for r in results if r.source_id == "S20")
    assert fixture is not None
    query.closed = original.disconnected = True  # any query after bootstrap fails
    # Intentionally wrong free text: only typed fact selection is trusted.
    t = Transport([
        reply("INFORMATION", "Sho has AC 99; a shield increases AC.", ("stat:sho-rembo:ac",)),
        reply("INFORMATION", None, ("stat:sho-rembo:dex", "stat:sho-rembo:ac")),
        reply("UNKNOWN", "Opponent private AC is unavailable.", ("scope",)),
        reply("UNKNOWN", "That statistic is not available.", ()),
    ])
    planner = PlanTransport([])
    dice = FixedRollSource((6, 1, *([1]*60)))
    # The stationary S20 source is a TEST_ONLY regression fixture (DES-018.7.4); its rules snapshot is what matters here.
    service = CombatSessionService(battle_fixtures=(fixture,),
        fixture_modifier_policy=SimpleNamespace(interpret=lambda ctx: None),
        roll_source_factory=lambda: dice, conversation_agent=t.agent(),
        whole_party=whole_party, party_plan_agent=planner.agent() if whole_party else None)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(), combat_session_handler=service)
    return app, service, dice, fixture, t, planner


@pytest.mark.parametrize("whole_party", [True, False])
def test_s20_sho_query_both_boundaries(whole_party):
    app, service, dice, fixture, t, planner = build(whole_party=whole_party)
    with TestClient(app) as client:
        v = start(client, fixture)
        active = service._sessions["s1"]
        engine = active.engine
        before = (state(active,dice), snapshot(service,dice), active.round_token,
                  active.round_draft, active.round_question)
        actor = engine._actors["sho-rembo"]
        ac, contributions = engine.provider.effective_ac(actor,engine.profile)
        def send(text, ident):
            return (declare(client,v,text,ident=ident) if whole_party
                    else act(client,v,text,action_id=ident))
        result = send("What is Sho's AC?", "ac")
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        assert f"Sho-Rembo: AC = {ac}." in result["message"]
        assert ac == 1
        assert "99" not in result["message"] and "increases" not in result["message"]
        assert result["combat"]["next_decision"] == v["next_decision"]
        facts = inputs(t)[0]["facts"]
        fact = facts["stat:sho-rembo:ac"]
        assert fact["value"] == ac and fact["basis"] == "derived"
        assert [c["amount"] for c in fact["contributions"]] == [c.amount for c in contributions]
        assert [c["amount"] for c in fact["contributions"]] == [3,-1,-1,0]
        assert "Plate mail: 3" in result["message"]
        assert "+1 shield: -1" in result["message"]
        assert "Dexterity adjustment: +0" in result["message"]
        for foe in fixture.definition.opposing_forces[0].side.members:
            ident = foe.encounter_actor_id
            assert not any(k.startswith("stat:"+ident+":") for k in facts)
            assert set(facts["actor:"+ident]) == {"name","side","status"}
        follow = send("And his dexterity and how did you get that?", "follow")
        assert "Dexterity (DEX) = 9." in follow["message"]
        assert f"AC = {ac}." in follow["message"]
        # Party queries do not repeat a stale decision in the chat reply.
        # Legacy single-actor display is retained.
        answer = inputs(t)[1]["conversation"][0]["answer"]
        if whole_party:
            assert result["message"] == answer
        else:
            assert result["message"].startswith(answer + "\n\n")
        assert answer.endswith("Dexterity adjustment: +0.")
        assert "unavailable" in send("What is the enemy's AC?", "enemy")["message"]
        assert "not available" in send("What is his unrecorded luck score?", "unknown")["message"]
        assert before == (state(active,dice), snapshot(service,dice), active.round_token,
                          active.round_draft, active.round_question)
        assert not planner.calls


def test_authoritative_projection_uses_override_final_and_unknown():
    _, service, _, fixture, _, _ = build(whole_party=False)
    engine=service._fresh_encounter("test", fixture.fixture_id).engine
    a=engine._actors["sho-rembo"]
    with engine._lock:
        base=engine._player_character_statistics(a)
        changed=replace(a,scenario_overrides=a.scenario_overrides+
                        (ScenarioOverride("DEX",9,16,"TEST_ONLY"),))
        projected=engine._player_character_statistics(changed)
        assert projected["effective_abilities"]["DEX"] == 16
        assert projected["armor_class"]["value"] == engine.provider.effective_ac(changed,engine.profile)[0]
        assert projected["armor_class"]["value"] == base["armor_class"]["value"]-2
        final=engine._player_character_statistics(replace(changed,armor_class_source=4))
        assert final["armor_class"] == {"value":4,"basis":"final","contributions":[]}
        missing=replace(a,ability_scores=tuple(v for v in a.ability_scores if v.name!="DEX"))
        unknown=engine._player_character_statistics(missing)
        assert "DEX" not in unknown["effective_abilities"] and "armor_class" not in unknown
        assert engine._player_character_statistics(fixture.definition.opposing_forces[0].side.members[0])=={}
    rows=({"actor_id":"pc","name":"PC","side_id":"party","hp_current":1,"hp_max":2,**final},
          {"actor_id":"foe","name":"Foe","side_id":"other","hp_current":99,**projected})
    facts=facts_for(rows,party_side="party",pending_actor="pc",allowed_targets=("foe",),round_index=1)
    assert "stat:foe:ac" not in facts and "stat:foe:dex" not in facts
    assert validate_decision(json.dumps(reply("INFORMATION","wrong",("stat:pc:ac",))),facts).answer == (
        "PC: AC = 4. This is the recorded final AC; no additional adjustments are applied.")
    unavailable = validate_decision(json.dumps(reply("INFORMATION",
        "Opponent AC is not known.", ("stat:foe:ac",))), facts)
    assert unavailable.answer == "Opponent AC is not known." and unavailable.evidence == ()
    # Advisory citations on ACTION are discarded, never rendered as stats
    # or handed to the Combat specialist. Ancillary answer is discarded too.
    action = validate_decision(json.dumps(reply("ACTION",None,("stat:pc:ac","stat:foe:ac"))),facts)
    assert action.route == "ACTION" and action.answer == "" and action.evidence == ()
    mixed = validate_decision(json.dumps(reply("ACTION","PC: AC = 4.",("stat:pc:ac",))),facts)
    assert mixed.route == "ACTION" and mixed.answer == "" and mixed.evidence == ()
