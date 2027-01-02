"""DES-001.7.1.2: permanent party-of-four battles composed from the approved review. SQL and model doubles only."""
from copy import deepcopy
import json
import logging

import pytest
from fastapi.testclient import TestClient

from aidm import b1_live
from aidm.b1_live import prepare_reviewed_battles
from aidm.combat.test.ralt_support import G, battles, engine_for, journal, play_round, ralt_battle, ralt_inputs, service
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_missile_uat_recovery import Table
from aidm.combat.test.test_party_plan import start
from aidm.combat.test.test_sensible_intentions import dm_action, proposal, row, update
from aidm.config import load_config
from aidm.counter_assets import counter_image
from aidm.illumination.reference import migration_seed_reference
from aidm.illumination.scenes import attach_lighting
from aidm.movement import MoveIntent
from aidm.movement_live import (RALT_FIXTURE_ID, RALT_FIXTURE_IDS, RALT_STARTS, compose_ralt_review,
    prepare_playable_fixtures)
from aidm.spatial_config import SpatialDataRequired
from aidm.web.app import create_chat_app

DAGGER = ("ralt", "dagger")
ADDED = tuple(f"reviewed-{s.lower()}-ralt-v1" for s in RALT_STARTS)


@pytest.fixture(scope="module")
def offered():
    return {f.fixture_id: f for f in battles()}


@pytest.fixture(scope="module")
def lit(offered):
    return {i: attach_lighting((offered[i],), migration_seed_reference()).fixtures[0] for i in ADDED}


def prepared(config, query):
    _, results = prepare_reviewed_battles(query, config)
    return prepare_playable_fixtures(query, config, tuple(r.fixture for r in results))


def test_one_approved_review_offers_every_party_of_four_and_changes_no_other_battle():
    query, _, config = ralt_inputs()
    before = deepcopy(config)
    without = prepared({k: v for k, v in config.items() if k != "movement_review_ralt"}, query)
    after = prepared(config, query)
    assert config == before, "the approved review is read, never edited"
    assert len(without) == 6 and after[:6] == without
    assert all(len(f.definition.party.members) == 3 for f in without)
    assert [f.fixture_id for f in after[6:]] == [RALT_FIXTURE_ID, *ADDED] and set(RALT_FIXTURE_IDS) == {
        RALT_FIXTURE_ID, *ADDED}
    assert {f.display_label for f in after[7:]} == {
        "B1 S12 with Ralt (party of four) 4 Gnolls — movement", "B1 S15 with Ralt (party of four) 5 Hobgoblins — movement",
        "B1 S16 with Ralt (party of four) 8 Goblins — movement", "B1 S20 with Ralt (party of four) 4 Bandits — movement"}


def test_only_these_five_battles_ask_for_spells_at_random(offered):
    # The Project Owner, 2 January 2027. What is drawn and how it plays: aidm/test/test_reviewed_casting.py.
    assert {i for i, f in offered.items() if f.spells_at_random} == RALT_FIXTURE_IDS
    assert {offered[i].spells_at_random for i in RALT_FIXTURE_IDS} == {2}


@pytest.mark.parametrize("source_id", RALT_STARTS)
def test_each_battle_is_its_approved_scene_with_the_approved_party(offered, source_id):
    four, three = offered[f"reviewed-{source_id.lower()}-ralt-v1"], offered[f"b1.stock.{source_id[1:]}"]
    approved = offered[RALT_FIXTURE_ID]
    assert four.status == "READY"
    assert [a.encounter_actor_id for a in four.definition.party.members] == ["alho", "evro", "sho-rembo", "ralt"]
    # Ralt and the others are the reviewed S25 party: identity, statistics, test loadout, spells and human control.
    assert four.definition.party.members == approved.definition.party.members
    ralt = four.definition.party.members[3]
    assert (ralt.hp_current, ralt.hp_max, ralt.class_level_ref, ralt.controller.value, ralt.prepared_spells) == (
        4, 4, "human.magic-user.1", "HUMAN", ("MAGIC_MISSILE",))
    assert four.rules_snapshot.effective_ac(ralt, four.profile)[0] == 8
    assert {i.verification for a in four.definition.party.members for i in a.equipped_items} == {"REVIEWED_TEST_LOADOUT"}
    # The monsters and every approved place are those of the three-character battle; only Ralt is added.
    foes = lambda f: [a for a in f.definition.members if a not in f.definition.party.members]
    assert foes(four) == foes(three)
    places = [{n.entity_id: n for n in engine_for(f)[0].spatial_provider.snapshot().nodes} for f in (four, three)]
    added = places[0].pop("ralt")
    at = [{k: (n.x_ft, n.y_ft, n.z_ft) for k, n in p.items()} for p in places]
    assert at[0] == at[1] and (added.x_ft, added.y_ft) == RALT_STARTS[source_id]


@pytest.mark.parametrize("ident", ADDED)
def test_ralt_starts_free_and_sees_a_target_beyond_dagger_reach(offered, lit, ident):
    engine, _ = engine_for(lit[ident])
    foes = [a.encounter_actor_id for a in lit[ident].definition.members if a not in lit[ident].definition.party.members]
    facts = [engine.spatial_provider.get_facts("ralt", f) for f in foes]
    assert not engine._engaging_opponents("ralt")
    assert any(f.has_line_of_sight for f in facts) and max(f.distance_ft for f in facts) > 30
    assert lit[ident].lighting is not None and any(engine.sight_of("ralt", f).visible for f in foes)
    assert engine.ammunition_snapshot() == {("alho", "shortbow"): 4, DAGGER: 4}


def test_ralt_moves_in_every_battle_and_throws_at_a_visible_bandit(offered, lit):
    for ident in ADDED:
        engine, _ = engine_for(offered[ident], faces=(6, 3, 6, 3, 2))
        x, y, _z = next((n.x_ft, n.y_ft, n.z_ft) for n in engine.spatial_provider.snapshot().nodes if n.entity_id == "ralt")
        play_round(engine, {}, moves=[MoveIntent("ralt", (x, y - 1, 0))], ident="walk")
        now = next(n for n in engine.spatial_provider.snapshot().nodes if n.entity_id == "ralt")
        assert (now.x_ft, now.y_ft) == (x, y - 1), ident
    engine, _ = engine_for(lit["reviewed-s20-ralt-v1"], faces=(6, 3, 2))
    bandits = [a.encounter_actor_id for a in engine.definition.members if a not in engine.definition.party.members]
    legal = engine.legal_intent_targets(engine.preflight_attack("ralt", "ATTACK_MISSILE", "dagger"))
    assert sorted(legal) == bandits[:2], "the two he can see; Bandit 3 is nearer but in the dark"
    play_round(engine, {"ralt": ("ATTACK_MISSILE", "dagger", bandits[0])})
    assert journal(engine, "MISSILE_RESOLVED")[-1].details["ammunition"] == {
        **journal(engine, "MISSILE_RESOLVED")[-1].details["ammunition"], "before": 4, "after": 3}


@pytest.mark.parametrize("speaker", [None, "ralt"])
def test_ralt_is_commanded_by_the_party_or_by_himself_and_reset_restores_the_reviewed_loadout(lit, speaker):
    fixture = lit["reviewed-s20-ralt-v1"]
    engine, _ = engine_for(fixture)
    foe = engine.legal_intent_targets(engine.preflight_attack("ralt", "ATTACK_MISSILE", "dagger"))[0]
    name = engine._actors[foe].display_name
    text = f"{'I throw' if speaker else 'Ralt throws'} a dagger at {name}."
    rest = "Alho and Sho-Rembo hold."
    hold = [row(a, None, action="HOLD", approach=False) for a in ("alho", "sho-rembo")]
    throw = row("ralt", foe, weapon="dagger", action="ATTACK_MISSILE", approach=False)
    held = dm_action(update("alho", "Alho and Sho-Rembo hold"), update("sho-rembo", "Alho and Sho-Rembo hold"))
    with Table(fixture, [dm_action(update("ralt", text[:-1], ordinary=True, target=foe)), held],
               [proposal(throw), proposal(*hold)] if speaker else [proposal(throw, *hold)]) as table:
        assert "ralt" in {s["actor_id"] for s in table.view["available_speakers"]}

        def say(words, ident, **who):
            decision = table.view["next_decision"]
            reply = table.client.post("/api/turn", json={
                "session_id": "s1", "message": words, "correlation_id": "corr-" + ident, **who,
                "combat": {"kind": "DECLARE", "encounter_id": table.view["encounter_id"], "client_action_id": ident,
                           "actor_id": decision["actor_id"], "decision_token": decision["decision_token"],
                           "expected_encounter_version": table.view["state_version"],
                           "log_since_sequence": table.view["log_next_cursor"]}}).json()
            table.view = reply["combat"]
            return reply
        reply = say(text, "a1", **({"speaker_actor_id": "ralt"} if speaker else {}))
        if speaker:     # his own order is accepted; the round waits for the others
            assert table.view["current_round"] == 1 and table.svc._sessions["s1"].round_draft == (throw,), reply["message"]
            reply = say(rest, "a2")
        assert table.view["current_round"] == 2, reply["message"]
        assert table.engine.ammunition_snapshot()[DAGGER] == 3
        fresh = table.client.post("/api/turn", json={"session_id": "s1", "combat": {
            "kind": "RESET", "encounter_id": table.view["encounter_id"], "fixture_id": fixture.fixture_id}}).json()["combat"]
        assert fresh["fixture_id"] == fixture.fixture_id and fresh["current_round"] == 1
        assert table.engine.ammunition_snapshot() == {("alho", "shortbow"): 4, DAGGER: 4}


def test_the_page_offers_each_battle_and_shows_ralts_portrait_daggers_and_prepared_spell(offered, lit):
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service(*{**offered, **lit}.values())[0])
    with TestClient(app) as client:
        page = client.get("/chat").text
        for n, ident in enumerate(ADDED):
            assert page.count(f'<option value="{ident}">{lit[ident].display_label} — READY</option>') == 1
            view = start(client, lit[ident], session=f"s{n}")
            status = {a["actor_id"]: a for a in view["party_status"]}
            assert status["ralt"]["prepared_spells"] == ["Magic Missile"] and status["alho"]["prepared_spells"] == []
            ralt = next(c for c in view["geoviewer"]["combatants"] if c["actor_id"] == "ralt")
            assert ralt["counter"] == "ralt" and counter_image("ralt") is not None
            assert ralt["details"]["ammunition"] == [{"weapon": "Dagger", "remaining": 4}]


@pytest.mark.parametrize("faces", [(6, 3, 20, 8), (3, 3, 20, 8, 1)], ids=["Alho acts first", "a tied round"])
def test_a_battle_is_won_when_the_last_foe_falls_even_in_a_tied_round(faces):
    """Until 2 January 2027 a battle that ended in a tied round was closed twice, and the page asked for a ruling."""
    beside = {"alho": (4, 0), G[0]: (9, 0), "ralt": (4, 25), "evro": (-6, 12), "sho-rembo": (-6, 34)}
    holds = (row("sho-rembo", None, action="HOLD", approach=False), row("ralt", None, action="HOLD", approach=False))
    words = "Alho attacks Goblin 1 with her flail. Sho-Rembo holds position. Ralt holds."
    orders = dm_action(update("alho", "Alho attacks Goblin 1 with her flail", ordinary=True, target=G[0]),
                       update("sho-rembo", "Sho-Rembo holds position"), update("ralt", "Ralt holds"))
    with Table(ralt_battle(at=beside), [orders], [proposal(row("alho", G[0], weapon="flail", approach=False), *holds)],
               faces=faces) as table:
        for goblin in G[1:]:
            table.engine._hp[goblin] = 0
        out = table.say(words)
        assert (out["status"], out["error"], out["combat"]["outcome"]) == ("COMPLETED", None, "PARTY_VICTORY"), out["message"]
        assert "ruling" not in out["message"] and out["message"].count("PARTY_VICTORY") == 1
        for kind in ("TERMINAL_ROUND_ACCOUNTED", "ENCOUNTER_TERMINAL"):
            assert len(journal(table.engine, kind)) == 1


# --- approvals ------------------------------------------------------------------------------------------------------

def test_the_start_positions_are_the_ones_submitted_for_review():
    # A change here needs a new BON review: the scene receipts were given before Ralt was added.
    assert RALT_STARTS == {"S12": (-5, 21), "S15": (-7, 24), "S16": (-6, 7), "S20": (2, 20)}


def test_no_receipt_or_private_fact_is_invented_for_the_added_battles():
    _, _, config = ralt_inputs()
    scene, party = config["movement_reviews"]["S12"], config["movement_review_ralt"]
    composed = compose_ralt_review(config, "S12")
    assert composed["scene_review_ref"] == scene["scene_review_ref"] and composed["party_review_ref"] == party["party_review_ref"]
    assert composed["actors"] == party["actors"] and composed["missile"] == party["missile"]
    ralt = composed["positions"].pop("ralt")
    assert composed["positions"] == scene["positions"] and ralt["xyz"] == [*RALT_STARTS["S12"], 0]


@pytest.mark.parametrize("fault", [lambda r: r.update(party_review_ref=None),
                                   lambda r: r["actors"]["ralt"].update(prepared_spells=["SLEEP"]),
                                   lambda r: r["missile"].update(ordinary_character_shot_review_ref=None)])
def test_an_unapproved_party_of_four_offers_nothing_at_all(fault):
    with pytest.raises(SpatialDataRequired, match="movement_review_ralt"):
        battles(edit=fault)


def test_a_scene_with_no_room_for_ralt_drops_only_that_battle_and_says_so(caplog, monkeypatch):
    query, _, config = ralt_inputs()
    config["movement_reviews"]["S12"]["positions"]["evro"]["xyz"] = [*RALT_STARTS["S12"], 0]
    monkeypatch.setattr(logging.getLogger("aidm.technical"), "propagate", True)
    ids = [f.fixture_id for f in prepared(config, query)]
    assert "b1.stock.12" in ids and "reviewed-s12-ralt-v1" not in ids and len(ids) == 10
    said, = [r.getMessage() for r in caplog.records if r.name == "aidm.technical"]
    assert said.startswith("RALT BATTLE NOT OFFERED reviewed-s12-ralt-v1: ") and len(said) > 50


@pytest.mark.parametrize("room", [True, False])
def test_the_check_command_counts_the_party_of_four_apart_from_the_six(monkeypatch, tmp_path, capsys, room):
    query, _, config = ralt_inputs()
    config.pop("combat_reference", None)        # pinned by the release, not by the private file
    if not room:
        config["movement_reviews"]["S12"]["positions"]["evro"]["xyz"] = [*RALT_STARTS["S12"], 0]
    monkeypatch.setattr(b1_live, "_local_reader", lambda server, driver: (query, "a" * 40))
    review = tmp_path / "review.json"
    review.write_text(json.dumps(config), encoding="utf-8")
    assert b1_live.main(["check", "--review", str(review)]) == 0
    out = capsys.readouterr().out
    assert "SPATIAL READY 6/6" in out and f"PARTY OF FOUR READY {5 if room else 4}/5" in out
    assert ("NOT OFFERED reviewed-s12-ralt-v1" in out) is not room


def test_the_shared_rows_are_read_once_and_never_shared_by_reference():
    from aidm.movement_live import _read_once
    calls = []
    read = _read_once(lambda sql, params: calls.append(sql) or [{"n": 1}])
    read("q", ("a",))[0]["n"] = 9
    assert read("q", ["a"]) == [{"n": 1}] and read("q", ("b",)) == [{"n": 1}] and len(calls) == 2
