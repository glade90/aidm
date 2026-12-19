"""COMBAT-006 integrated controlled-provider replays on all five B1 arenas.

These exercise real DM-01/CB-01 wire contracts, validators, geometry and
round execution with scripted semantic replies, not configured-provider UAT.
"""
import pytest
from fastapi.testclient import TestClient

from aidm.b1_fixtures import read_candidates
from aidm.b1_live import prepare_reviewed_battles
from aidm.movement_live import prepare_playable_fixtures
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_movement import managed_order
from aidm.combat.test.test_party_plan import NarrationPolicy, declare, events, start
from aidm.combat.test.test_sensible_intentions import (
    DMTransport, Planning, dm_action, proposal, row, update,
)
from aidm.config import load_config
from aidm.test.test_all_b1_movement import OrdinaryModifierDouble, approved, inputs
from aidm.web.app import create_chat_app


@pytest.fixture(scope="module")
def movement_fixtures():
    query, base, config = inputs()
    cfg = approved(config)
    _, results = prepare_reviewed_battles(query, cfg)
    assert all(r.status == "READY" for r in results)
    fixtures = prepare_playable_fixtures(query, cfg, tuple(r.fixture for r in results))
    base.closed = True
    return fixtures


@pytest.mark.parametrize("source_id", ("S12", "S15", "S16", "S20", "S25"))
@pytest.mark.parametrize("correction", (False, True), ids=("direct", "clarification"))
def test_move_only_and_distant_approach(movement_fixtures, source_id, correction):
    candidate = next(c for c in read_candidates() if c.source_id == source_id)
    f = next(f for f in movement_fixtures if f.fixture_id == candidate.fixture_id)
    first, second, third = f.definition.opposing_forces[0].side.members[:3]
    t1, t2, t3 = (a.encounter_actor_id for a in (first, second, third))
    nodes = {n.entity_id: n for n in f.definition.battleground.spatial_snapshot.nodes}
    sho = nodes["sho-rembo"]
    destination = (sho.x_ft + 10, sho.y_ft, sho.z_ft)
    attack = row("alho", t1)
    move_only = managed_order("sho-rembo", destination=destination)
    movement_text = f"Sho moves to {destination} only; she does not attack."

    if correction:
        # The earlier attack ambiguity does not survive an explicit
        # replacement with a movement-only declaration.
        a_text = f"Alho attacks {first.display_name}."
        s_text = f"Sho attacks {third.display_name} or {second.display_name}."
        initial = f"{a_text} {s_text}"
        question = f"Which target should Sho-Rembo attack: {third.display_name} or {second.display_name}?"
        dm = DMTransport([
            dm_action(update("alho", a_text, ordinary=True, target=t1),
                      update("sho-rembo", s_text, alternatives=(t3, t2))),
            dm_action(update("sho-rembo", movement_text)),
        ])
        planning = Planning([
            proposal(status="CLARIFY", focus="sho-rembo", message=question),
            # Deliberately replay the stale target question once: it must be
            # rejected rather than presented again, then the valid repair
            # must retain the unaffected Alho draft.
            proposal(status="CLARIFY", focus="sho-rembo", message=question),
            proposal(move_only),
        ])
    else:
        a_text = f"Alho advances toward {first.display_name} and attacks."
        initial = f"{a_text} {movement_text}"
        dm = DMTransport([dm_action(update("alho", a_text),
                                    update("sho-rembo", movement_text))])
        planning = Planning([proposal(attack, move_only)])

    dice = FixedRollSource((6, 3, *([1] * 20)))
    service = CombatSessionService(
        whole_party=True, party_plan_agent=planning.agent(),
        conversation_agent=dm.agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: dice, battle_fixtures=movement_fixtures,
        require_authoritative_rules=True, fixture_modifier_policy=OrdinaryModifierDouble(),
    )
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}),
                          logger=FakeLogger(), combat_session_handler=service)
    with TestClient(app) as client:
        view = start(client, f)
        active = service._sessions["s1"]
        engine = active.engine
        initial_graph = engine.spatial_provider.snapshot()
        for actor_id, target in (("alho", t1), ("sho-rembo", t3)):
            intent = engine.preflight_attack(actor_id, "ATTACK_MELEE",
                                              engine._wielded_refs[actor_id])
            assert target not in engine.legal_intent_targets(intent)
            assert target in engine.legal_intent_targets(intent, prospective=True)

        reply = declare(client, view, initial, ident="first")
        saved = None
        if correction:
            assert reply["combat"]["next_decision"]["prompt"] == question, reply
            assert reply["combat"]["current_round"] == 1
            assert dice.cursor == 0 and not events(engine, "SIDE_INITIATIVE")
            assert engine.spatial_provider.snapshot() == initial_graph
            assert len(active.round_draft) == 1
            saved = active.round_draft[0]
            assert saved.actor_id == "alho" and saved.approach and saved.target_id == t1
            reply = declare(client, reply["combat"], movement_text, ident="correction")
            assert len(planning.calls) == 3
            assert planning.calls[-1]["request"]["repair_reason"]["code"] == "CLARIFICATION_NO_PROGRESS"
            assert planning.calls[-1]["request"]["original_player_text"] == movement_text
            assert planning.calls[-1]["addressed_actor_ids"] == ["sho-rembo"]
        else:
            assert len(planning.calls) == 1

        assert reply["combat"]["current_round"] == 2, reply
        assert not engine._blocked_reason
        accepted = {o.actor_id: o for o in active.round_history[0][1]}
        assert accepted["sho-rembo"] == move_only
        assert accepted["alho"].approach and accepted["alho"].target_id == t1
        assert accepted["alho"].weapon_ref == "flail"
        assert engine._wielded_refs["sho-rembo"] == "handaxe"
        if saved is not None:
            assert accepted["alho"] == saved
        moved = {e.actor_id for e in events(engine, "MOVEMENT_RESOLVED")
                 if e.details["actual_feet"] > 0}
        assert moved == {"alho", "sho-rembo"}
        assert {e.actor_id for e in events(engine, "MELEE_RESOLVED")} == {"alho"}
        assert not events(engine, "MISSILE_RESOLVED")
        after = next(n for n in engine.spatial_provider.snapshot().nodes
                     if n.entity_id == "sho-rembo")
        assert (after.x_ft, after.y_ft, after.z_ft) == pytest.approx(destination)
        assert len(events(engine, "SIDE_INITIATIVE")) == 1
        assert engine.clock_runtime.player_clock()["completed_combat_rounds"] == 1
        assert dice.cursor == 3
