"""AIDM-DES-017.3: DISEASED is one more flag in the shared ledger, and only a flag."""
from fastapi.testclient import TestClient

from aidm.combat.condition_bridge import VerifiedConditionEffect
from aidm.combat.conditions import ConditionErrorCode, ConditionStateService, ConditionStatus
from aidm.combat.test import test_condition_runtime as live
from aidm.combat.test.test_combat_session import act, log, start
from aidm.combat.test.test_conditions import actors, apply, ready, rejected, remove

RULE = "synthetic.exposure"


def test_it_is_registered_applied_and_queried_with_its_provenance():
    service, authority, index = ready()
    request = apply(service, authority, "pc-alpha", "DISEASED", source=RULE)
    receipt = service.apply(request)
    row = service.get_active("pc-alpha")
    found, = row.active
    assert (found.code, found.actor_id, found.status) == ("DISEASED", "pc-alpha", ConditionStatus.ACTIVE)
    assert (found.source_rule_ref, found.ruleset_ref, found.cause_event_id) == (RULE, "mentzer.synthetic", "event-1")
    assert (receipt.correlation_id, receipt.prior_version, receipt.new_version, row.condition_version) == (
        "corr-action-event-1", 0, 1, 1)
    assert service.read_action_receipt("action-event-1") == receipt
    assert index.get("pc-alpha").hp_current == 8


def test_replay_changes_nothing_and_a_second_event_is_refused():
    service, authority, _ = ready()
    request = apply(service, authority, "pc-alpha", "DISEASED")
    first, before = service.apply(request), service.snapshot()
    assert service.apply(request) == first and service.snapshot() == before
    again = apply(service, authority, "pc-alpha", "DISEASED", event="event-2")
    rejected(service, ConditionErrorCode.UNSUPPORTED_STACKING, lambda: service.apply(again))


def test_other_actors_are_untouched_and_a_hidden_creature_stays_hidden():
    service, authority, _ = ready()
    others = {i: service.get_active(i) for i in ("pc-alpha", "mob-1")}
    service.apply(apply(service, authority, "mob-hidden", "DISEASED"))
    assert {i: service.get_active(i) for i in others} == others
    everyone = ("pc-alpha", "mob-1", "mob-hidden")
    assert [service.get_player_safe(i, visible_actor_ids=everyone) for i in everyone] == [(), (), ()]


def test_it_stands_beside_every_other_condition_and_is_removed_alone():
    service, authority, _ = ready()
    codes = ("POISONED", "NAUSEATED", "ASLEEP", "DISEASED")
    for n, code in enumerate(codes):
        service.apply(apply(service, authority, "pc-alpha", code, event=f"e{n}"))
    assert service.get_player_safe("pc-alpha", visible_actor_ids=("pc-alpha",)) == tuple(sorted(codes))
    service.remove(remove(service, authority, "pc-alpha", "inst-e3", "cleared"))
    assert [c.code for c in service.get_active("pc-alpha").active] == list(codes[:3])
    service.apply(apply(service, authority, "pc-alpha", "DISEASED", event="later"))
    restored = ConditionStateService.restore(service.snapshot(), actors(), authority)
    assert restored.get_active("pc-alpha") == service.get_active("pc-alpha")


def fight(monkeypatch, condition):
    """Two whole rounds through the real session, bridge and clock. In round 1 a synthetic rule may apply the condition."""
    def effect(self, event, clock):
        if condition is None or event.round_index != 1 or event.actor_id != "orc-01":
            return None
        ident = f"{event.encounter_id}:event:{event.seq}"
        return VerifiedConditionEffect(ident, event.details["target_id"], condition, "APPLY", ident + ":instance", RULE,
                                       "synthetic.profile", source_actor_id=event.actor_id,
                                       applied_at_game_seconds=clock.elapsed_game_seconds, rule_verified=True)
    monkeypatch.setattr(live.SyntheticHitRules, "effect_for_hit", effect)
    # Round 1: only Orc 1 hits, on Evro, for 1 point. Round 2: Evro still attacks, and hits.
    app, service, runtimes, clock, _, dice, _, _ = live.make_app(
        faces=(6, 2, 1, 20, 1, 1, 1, 6, 2, 20, 1, 1, 1, 1, 6, 2))
    with TestClient(app) as client:
        view = start(client)["combat"]
        while view["current_round"] < 3:
            view = act(client, view, "HOLD", action_id=f"hold-{view['state_version']}-{view['log_next_cursor']}")["combat"]
        engine, ledger = service._sessions["s1"].engine, runtimes[0].conditions
        before = ledger.snapshot()
        shown = {a["actor_id"]: a["conditions"] for a in log(client, view)["combat"]["party_status"]}
        assert ledger.snapshot() == before
        return {
            "held": [(c.code, c.actor_id, c.expiry_at_game_seconds) for i in engine._actors
                     for c in ledger.get_active(i).active],
            "shown": shown, "seconds": clock.read_clock().elapsed_game_seconds,
            "fight": (dice.cursor, engine.snapshot()["hp"], {i: engine.can_declare(i) for i in engine._actors}, [
                (e.kind, e.actor_id, e.details.get("target_id"), e.details.get("modified_hit"), e.details.get("damage"))
                for e in engine.journal() if not e.kind.startswith("CONDITION_")])}


def test_a_fight_with_it_is_the_same_fight(monkeypatch):
    plain, ill = fight(monkeypatch, None), fight(monkeypatch, "DISEASED")
    assert ill["held"] == [("DISEASED", "evro", None)] and ill["seconds"] == 20       # two rounds on: still there
    assert ill["shown"] == {**plain["shown"], "evro": ["DISEASED"]} and plain["held"] == []
    assert ill["fight"] == plain["fight"]
    assert any(row[:2] == ("MELEE_RESOLVED", "evro") and row[4] for row in ill["fight"][3])
