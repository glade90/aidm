"""AIDM-DES-018.2.3 — the owner's 25 Dec S25 sequence, word for word, through the real web app."""
from fastapi.testclient import TestClient

from aidm.combat.test.test_party_plan import declare
from aidm.illumination.test.s25_live_rig import app_for, light, order


def test_s25_drop_then_pick_up_then_the_other_player_holds():
    drop, pick, hold = "Alho drops the lantern.", "Alho picks up the lantern.", "Sho-Rembo holds position."
    app, service, _, planner = app_for([light("DROP", drop), light("PICK_UP", pick), order("sho-rembo", hold)])
    with TestClient(app) as client:
        view = client.post("/api/turn", json={"session_id": "s1", "correlation_id": "start", "combat": {
            "kind": "START", "fixture_id": "reviewed-movement-v1"}}).json()["combat"]
        first = declare(client, view, drop, ident="d1")
        assert first["message"].startswith("Alho: Lantern put down. The round has not started.")
        assert first["combat"]["next_decision"]["actor_id"] == "alho", "dropping is free: Alho still has her action"
        second = declare(client, first["combat"], pick, ident="d2")
        assert second["message"].startswith("Alho: Lantern picked up. The round has not started.")
        assert second["message"].count("Alho") == 1 and "Evro" not in second["message"]
        assert second["combat"]["next_decision"]["actor_id"] == "sho-rembo"
        assert "Alho" not in second["combat"]["next_decision"]["prompt"]
        third = declare(client, second["combat"], hold, ident="d3")
        assert third["combat"]["current_round"] == 2, third["message"]
        assert third["combat"]["next_decision"]["prompt"] == "Party: declare round 2 intentions for Alho, Sho-Rembo."
    asked = [[a["actor_id"] for a in c["actors"]] for c in planner.contexts if c["request"]["operation"] == "HUMAN"]
    assert asked == [["alho", "sho-rembo"], ["sho-rembo"], ["sho-rembo"]], "never Evro, and never Alho once she has acted"
