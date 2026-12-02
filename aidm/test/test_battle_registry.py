"""DES-001.7.1: catalogue-backed registry through real Meta and Combat."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.battle_registry import BattleFixture, prepare_test_battle
from aidm.catalogue import MonsterCatalogue, MonsterTestScenarios, NotPlayable
from aidm.combat.dice import FixedRollSource
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.session import CombatSessionService, ScriptedIntentPolicy
from aidm.combat.state import ActorPlacement, MeleeEligibility
from aidm.combat.test.test_combat_session import FakeLogger, act
from aidm.config import load_config
from aidm.test.test_catalogue_combat import prepared_pair
from aidm.web.app import create_chat_app


PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True)


def prepare(fake, template, code="ORC-T001-A", profile=PROFILE, supported=lambda p: True):
    return prepare_test_battle(
        MonsterTestScenarios(fake), MonsterCatalogue(fake), scenario_code=code,
        authored_template=template, profile=profile,
        mechanics_verified_ref="owner.verified.test.melee1", mechanics_supported=supported,
    )


def two_foes(fake, template):
    """Explicit synthetic two-actor authored scene, not B1 or a new species."""
    force = template.opposing_forces[0]
    originals = force.side.members[:2]
    renamed = tuple(replace(a, encounter_actor_id=f"raider-{i:02d}",
                            display_name=f"Raider {i}")
                    for i, a in enumerate(originals, 1))
    ids = tuple(a.encounter_actor_id for a in renamed)
    new_group = replace(force.groups[0], member_actor_ids=ids)
    new_force = replace(force, side=replace(force.side, members=renamed), groups=(new_group,))
    party_ids = {a.encounter_actor_id for a in template.party.members}
    area = replace(template.battleground,
                   initial_placements=tuple(p for p in template.battleground.initial_placements
                                            if p.actor_id in party_ids)
                   + tuple(ActorPlacement(i, template.battleground.initial_placements[0].position)
                           for i in ids),
                   melee_relations=tuple(MeleeEligibility(p, i, True)
                                         for p in sorted(party_ids) for i in ids))
    row = fake.scenarios[1]
    roster = json.loads(row["MonsterRosterJson"])[:2]
    for r, i in zip(roster, ids):
        r["actor_id"] = i
    row["MonsterRosterJson"] = json.dumps(roster)
    row["MonsterCount"] = 2
    return replace(template, opposing_forces=(new_force,), battleground=area)


def turn(client, fixture, *, session="s1", old=None):
    intent = {"kind": "START" if old is None else "RESET", "fixture_id": fixture}
    if old is not None:
        intent["encounter_id"] = old
    response = client.post("/api/turn", json={"session_id": session, "combat": intent})
    assert response.status_code == 200
    return response.json()


def test_two_prepared_fixtures_select_play_switch_reset_and_isolate_without_sql():
    fake, _, template = prepared_pair()
    first = prepare(fake, template)
    second = prepare(fake, two_foes(fake, template), "ORC-T001-B")
    for battle in (first, second):
        graph = battle.definition.battleground.spatial_provider()
        assert len(graph.snapshot().nodes) == len(battle.definition.members)
        assert all(graph.get_relation(a.encounter_actor_id, b.encounter_actor_id).melee_eligible
                   for a in battle.definition.party.members
                   for b in battle.definition.opposing_forces[0].side.members)
    fake.disconnected = True
    sources = []

    def rolls():
        source = FixedRollSource((6, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1))
        sources.append(source)
        return source

    from aidm.combat.test.conversation_fixture import FixtureConversation
    dm = FixtureConversation({"Is Raider 2 alive?": "Raider 2 is still in the fight."})
    service = CombatSessionService(battle_fixtures=(first, second), roll_source_factory=rolls,
                                   conversation_agent=dm)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}),
                          logger=FakeLogger(), combat_session_handler=service)
    with TestClient(app) as client:
        html = client.get("/chat").text
        assert '<option value="ORC-T001-A">' in html
        assert '<option value="ORC-T001-B">' in html
        assert '<option value="b1.stock.12" disabled>' in html
        assert "They might parlay" not in html
        a = turn(client, first.fixture_id)["combat"]
        assert a["fixture_id"] == first.fixture_id
        assert a["fixture_status"] == "TEST_ONLY"
        assert len(a["next_decision"]["allowed_targets"]) == 3
        engine = service._sessions["s1"].engine
        assert engine.snapshot()["hp"]["orc-01"] == 6
        assert turn(client, second.fixture_id)["status"] == "BLOCKED"
        assert service._sessions["s1"].engine is engine
        other = turn(client, first.fixture_id, session="s2")["combat"]
        assert other["encounter_id"] != a["encounter_id"]
        b = turn(client, second.fixture_id, old=a["encounter_id"])["combat"]
        assert b["encounter_id"] != a["encounter_id"]
        assert b["next_decision"]["allowed_targets"] == ["raider-01", "raider-02"]
        new_engine = service._sessions["s1"].engine
        assert new_engine.snapshot()["hp"]["raider-01"] == 3
        assert new_engine.snapshot()["hp"]["raider-02"] == 2
        assert service._sessions["s2"].engine.snapshot()["hp"]["orc-01"] == 6
        assert act(client, a, "HOLD", action_id="old")["status"] == "BLOCKED"
        before = new_engine.snapshot()
        status = act(client, b, "Is Raider 2 alive?", action_id="status")
        assert "Raider 2 is still in the fight" in status["message"]
        assert new_engine.snapshot() == before
        invalid = act(client, b, "Raider 9", action_id="wrong")
        assert invalid["status"] == "NEEDS_PLAYER_INPUT"
        assert new_engine.snapshot() == before
        advanced = act(client, b, "Raider 2", action_id="real")
        assert advanced["status"] == "NEEDS_PLAYER_INPUT"
        assert any(e.kind == "MELEE_RESOLVED" and e.details["target_id"] == "raider-02"
                   for e in new_engine.journal())
        # All actors, including source-pinned HD1 monsters, execute real rolls.
        end_round = act(client, advanced["combat"], "HOLD", action_id="round")
        assert end_round["status"] == "NEEDS_PLAYER_INPUT"
        assert any(e.kind == "MELEE_RESOLVED" and e.actor_id == "raider-01"
                   for e in new_engine.journal())
        assert end_round["combat"]["current_round"] == 2
        restarted = turn(client, second.fixture_id, old=b["encounter_id"])["combat"]
        assert restarted["encounter_id"] != b["encounter_id"]
        assert service._sessions["s1"].engine.snapshot()["hp"]["raider-01"] == 3
        assert len(sources) == 4
        assert turn(client, "b1.stock.12", old=restarted["encounter_id"])["status"] == "BLOCKED"
        assert turn(client, "owner-canonical-3v3-fixture-v1",
                    old=restarted["encounter_id"])["combat"]["fixture_status"] == "TEST_ONLY"


@pytest.mark.parametrize("mode", ["draft", "special", "unsupported", "profile", "hd", "b1"])
def test_registry_rejects_unready_or_unimplemented_source(mode):
    fake, _, template = prepared_pair()
    code, profile, supported = "ORC-T001-A", PROFILE, lambda p: True
    if mode == "draft":
        fake.scenarios[0]["ReadyForExecution"] = 0
        fake.scenarios[0]["ScenarioStatus"] = "Specified"
    elif mode == "special":
        fake.monsters[0]["SpecialAttacksFeatures"] = "Unimplemented special"
    elif mode == "unsupported":
        supported = lambda p: False
    elif mode == "profile":
        profile = replace(PROFILE, magic_enabled=True)
    elif mode == "hd":
        fake.monsters[0]["HitDiceText"] = "unknown"
    else:
        code = "b1.stock.12"
    with pytest.raises(NotPlayable):
        prepare(fake, template, code, profile, supported)


def test_registry_validation_and_factory_menu():
    fake, _, template = prepared_pair()
    fixture = prepare(fake, template)
    with pytest.raises(NotPlayable):
        replace(fixture, fixture_id="B1-S12")
    with pytest.raises(NotPlayable):
        replace(fixture, dice=None)
    with pytest.raises(ValueError):
        CombatSessionService(battle_fixtures=(fixture, fixture))
    with pytest.raises(ValueError):
        CombatSessionService(battle_fixtures=("bad",))
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}),
                          logger=FakeLogger(), battle_fixtures=(fixture,))
    with TestClient(app) as client:
        assert '<option value="ORC-T001-A">' in client.get("/chat").text
    with pytest.raises(ValueError):
        create_chat_app(battle_fixtures=(fixture,), combat_session_handler=CombatSessionService())


def test_generic_scripted_target_shortcuts_and_ambiguity():
    policy = ScriptedIntentPolicy()
    def ask(text, ids):
        return policy.propose(player_text=text, actor_id="alho", allowed_targets=ids)
    assert ask("001", ("raider-01", "raider-02")) == ("ATTACK_MELEE", "raider-01")
    assert ask("Attack Raider 2", ("raider-01", "raider-02")) == ("ATTACK_MELEE", "raider-02")
    assert ask("2", ("raider-02", "guard-02")) == ("NEEDS_CLARIFICATION", None)
    assert ask("attack raider 9", ("raider-02",)) == ("NEEDS_CLARIFICATION", None)
