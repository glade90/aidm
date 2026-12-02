"""DES-001.7.4.1 — roster-based session targeting, actual engine and HTTP."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.battle_registry import BattleFixture, prepare_dice
from aidm.combat.dice import FixedRollSource
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.session import CombatSessionService, _exact_human_combat_choice
from aidm.combat.test.test_combat_session import FakeLogger, act, _LivePolicyThatMisreadsDigits
from aidm.config import load_config
from aidm.web.app import create_chat_app


PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True)


def fixture(*, down=False, hidden=True, all_ac=False, morale=False):
    original = canonical_three_vs_three().encounter
    mapping = dict(zip((a.encounter_actor_id for a in original.members),
                       ("hero-a", "ally-b", "hero-c", "enemy-a", "enemy-b", "secret-c")))
    names = ("Mira", "Beren", "Tess", "Goblin 1", "Glass Wyrm 1", "Veiled Shade 3")
    actors = []
    for index, actor in enumerate(original.members):
        changes = {"encounter_actor_id": mapping[actor.encounter_actor_id],
                   "display_name": names[index]}
        if index == 0 and all_ac:
            changes["armor_class_source"] = 3
        if index == 4 and down:
            changes["hp_current"] = 0
        if index == 5:
            changes["publicly_visible"] = not hidden
        actors.append(replace(actor, **changes))
    party = replace(original.party, side=replace(original.party.side, members=tuple(actors[:3])))
    force = original.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(actors[3:])),
                    groups=tuple(replace(g, member_actor_ids=tuple(mapping[i] for i in g.member_actor_ids))
                                 for g in force.groups))
    area = replace(original.battleground,
                   initial_placements=tuple(replace(p, actor_id=mapping[p.actor_id])
                                            for p in original.battleground.initial_placements),
                   melee_relations=tuple(replace(r, actor_a=mapping[r.actor_a], actor_b=mapping[r.actor_b])
                                         for r in original.battleground.melee_relations))
    definition = replace(original, party=party, opposing_forces=(force,), battleground=area)
    profile = replace(PROFILE, morale_enabled=morale)
    return BattleFixture("mixed-roster-test", definition, prepare_dice(definition, profile), profile)


def app_for(f, faces, policy=None, conversation_agent=None):
    source = FixedRollSource(faces)
    service = CombatSessionService(battle_fixtures=(f,), roll_source_factory=lambda: source,
                                   intent_policy=policy, conversation_agent=conversation_agent)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}),
                          logger=FakeLogger(), combat_session_handler=service)
    return app, service, source


def start(client, f):
    result = client.post("/api/turn", json={"session_id":"s1","combat":{
        "kind":"START","fixture_id":f.fixture_id}}).json()
    assert result["status"] == "NEEDS_PLAYER_INPUT", result
    return result["combat"]


@pytest.mark.parametrize("entry,expected", [
    ("Goblin 1","enemy-a"), ("Glass Wyrm 1","enemy-b"), ("enemy-b","enemy-b"),
    ("Attack Glass Wyrm 1","enemy-b"), ("1",None), ("Glass Wyrm 9",None),
    ("Attack Veiled Shade 3",None), ("secret-c",None), ("3",None),
])
def test_mixed_visible_roster_exact_choices_fail_closed_without_model(entry, expected):
    f = fixture()
    policy = _LivePolicyThatMisreadsDigits()
    app, service, source = app_for(f, (6,2,1,1), policy)
    with TestClient(app) as client:
        initial = start(client, f)
        assert initial["next_decision"]["allowed_targets"] == ["enemy-a","enemy-b"]
        engine = service._sessions["s1"].engine
        before = engine.snapshot()
        cursor = source.cursor
        result = act(client, initial, entry, action_id="mixed-choice")
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        assert policy.proposals == []
        if expected is None:
            assert engine.snapshot() == before and source.cursor == cursor
            assert result["combat"]["next_decision"] == initial["next_decision"]
        else:
            assert any(e.actor_id == "hero-a" and e.kind == "MELEE_RESOLVED"
                       and e.details["target_id"] == expected for e in engine.journal())
        public = json.dumps(result["combat"])
        assert "secret-c" not in public and "Veiled Shade" not in public
        assert "hidden_traits" not in public and "armor_class_source" not in public


def test_down_and_hidden_status_are_read_only_and_number_not_reassigned():
    f = fixture(down=True)
    policy = _LivePolicyThatMisreadsDigits()
    from aidm.combat.test.conversation_fixture import FixtureConversation
    dm = FixtureConversation({"Is Glass Wyrm 1 dead?": "Glass Wyrm 1 is down.",
        "Is Veiled Shade 3 alive?": "I cannot confirm that.",
        "Is Goblin 1 alive?": "Goblin 1 is still in the fight.",
        "Is 1 alive?": "I cannot confirm that."})
    app, service, source = app_for(f, (6,2), policy, conversation_agent=dm)
    with TestClient(app) as client:
        initial = start(client, f)
        engine = service._sessions["s1"].engine
        before, cursor = engine.snapshot(), source.cursor
        for n, (entry, expected) in enumerate((
            ("Is Glass Wyrm 1 dead?", "Glass Wyrm 1 is down"),
            ("Is Veiled Shade 3 alive?", "cannot confirm"),
            ("Is Goblin 1 alive?", "Goblin 1 is still in the fight"),
            ("Is 1 alive?", "cannot confirm"),
            ("Glass Wyrm 1", "already down"),
            ("1", "couldn't identify"),
        )):
            result = act(client, initial, entry, action_id=f"status-{n}")
            assert expected in result["message"]
            assert result["combat"]["next_decision"] == initial["next_decision"]
            assert engine.snapshot() == before and source.cursor == cursor
        assert not policy.proposals


@pytest.mark.parametrize("all_ac,expected", [(False,"ally-b"),(True,"hero-a")])
def test_enemy_npc_targets_first_supported_member_regardless_of_names_or_fixture_status(all_ac, expected):
    f = fixture(all_ac=all_ac, hidden=False)
    app, service, source = app_for(f, (2,6,1,1,1))
    with TestClient(app) as client:
        view = start(client, f)
        engine = service._sessions["s1"].engine
        attacks = [e for e in engine.journal() if e.kind == "MELEE_RESOLVED"]
        assert len(attacks) == 3
        assert {e.details["target_id"] for e in attacks} == {expected}
        assert source.cursor == 5
        assert view["next_decision"]["actor_id"] == "hero-a"


def test_automatic_ally_targeting_and_unavailable_reference_skip():
    f = fixture(hidden=False)
    app, service, source = app_for(f, (6,2,1))
    with TestClient(app) as client:
        initial = start(client, f)
        result = act(client, initial, "HOLD", action_id="ally-hold")
        assert result["combat"]["next_decision"]["actor_id"] == "hero-c"
        engine = service._sessions["s1"].engine
        attacks = [e for e in engine.journal() if e.kind == "MELEE_RESOLVED"]
        assert len(attacks) == 1 and attacks[0].actor_id == "ally-b"
        assert attacks[0].details["target_id"] == "enemy-a"
        actor = next(a for a in engine.definition.members if a.encounter_actor_id == "enemy-a")
        assert service._automatic_target(engine, actor, ("missing","enemy-b","hero-a")) is None
        assert source.cursor == 3


def test_withdrawn_visible_actor_is_not_reassigned_by_numeric_alias():
    # The engine excludes withdrawn actors from the current allowed tuple;
    # the retained visible roster still includes their stable labels.
    labels = {"left":"Goblin 1", "right":"Glass Wyrm 1", "fled":"Shade 2"}
    assert _exact_human_combat_choice("2", ("left","right"), labels) == ("NEEDS_CLARIFICATION",None)
    assert _exact_human_combat_choice("Shade 2", ("left","right"), labels) == ("NEEDS_CLARIFICATION",None)
    assert _exact_human_combat_choice("1", ("left",), labels) == ("NEEDS_CLARIFICATION",None)
