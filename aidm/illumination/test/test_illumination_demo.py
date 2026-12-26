"""AIDM-DES-018.2.3 — the offline UAT demo launcher (scripts/illumination_demo.py).

Purpose: Prove the review aid itself: it is loopback-only and reads no credentials, its scripted dice and planner give
         the same round every time, every lab can be started from the page, and one scripted round shows the two
         things BON cannot easily make a live model do on demand: a lit lantern carried across the floor, and a
         round in which nobody swings at an opponent nobody can see.
Usage:   python -m pytest aidm/illumination/test/test_illumination_demo.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aidm.combat.test.test_party_plan import declare, start

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "illumination_demo.py"
RIM = "lighting-lab-torch-rim-and-hands"
TIME = "lighting-lab-time-fuel-and-sources"
S25 = "lighting-lab-s25-lantern-and-movement"


def demo_module():
    spec = importlib.util.spec_from_file_location("illumination_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Fixture:
    def __init__(self, fixture_id):
        self.fixture_id = fixture_id


def lab_state(client, session="s1"):
    reply = client.get("/api/lighting-lab/state", params={"session_id": session})
    assert reply.status_code == 200, reply.text
    return reply.json()["lab"]


def log_text(reply):
    return " ".join(entry["text"] for entry in reply["combat"]["new_log_entries"])


def test_the_launcher_is_loopback_only_and_reads_no_credentials():
    source = SCRIPT.read_text(encoding="utf-8")
    assert 'HOST = "127.0.0.1"' in source and "0.0.0.0" not in source
    for needle in ("os.environ", "getenv", "load_config", "OPENAI", "dotenv", "requests", "urllib", "httpx"):
        assert needle not in source, needle
    assert "offline-demo-placeholder" in source, "the only literal handed to the policy object is an obvious placeholder"


def test_the_scripted_dice_give_the_party_the_first_move_and_miss_every_attack():
    dice = demo_module().DemoDice()
    first = dice.roll_sequence((6, 6))
    assert [f.face for f in first] == [6, 3] and [f.queue_position for f in first] == [0, 1]
    later = dice.roll_many(3, 20) + dice.roll_sequence((8,))
    assert [f.face for f in later] == [1, 1, 1, 1] and [f.queue_position for f in later] == [2, 3, 4, 5]
    assert dice.roll_sequence((6, 6))[0].face == 6, "the same initiative every round"


def test_the_demo_offers_all_five_labs_and_each_one_starts_with_its_referee_panel():
    app = demo_module().create_demo_app()
    with TestClient(app) as client:
        page = client.get("/chat").text
        assert 'id="lighting-lab"' in page and page.count('value="lighting-lab-') == 5
        for index, fixture_id in enumerate(("lighting-lab-torch-rim-and-hands", "lighting-lab-magic-and-daylight",
                                            TIME, "lighting-lab-infravision", S25)):
            view = start(client, Fixture(fixture_id), session=f"lab-{index}")
            assert view["fixture_id"] == fixture_id and view["state_version"] == 0
            lab = lab_state(client, f"lab-{index}")
            assert lab["scenario"]["fixture_id"] == fixture_id and lab["audit"]["clean"] is True


def test_a_scripted_round_in_lab_1_never_swings_at_the_opponent_nobody_can_see():
    app = demo_module().create_demo_app()
    with TestClient(app) as client:
        view = start(client, Fixture(RIM))
        before = lab_state(client)
        assert [r["visible"] for r in before["sight"] if r["observer_id"] == "exp-3" and r["target_id"] == "wild-2"] == [False]
        reply = declare(client, view, "Everyone fights what they can see.")
        text = log_text(reply)
        assert "Explorer 0 misses Creature 0" in text and "Explorer 2 misses Creature 1" in text
        assert "Creature 2" not in text, "the dark opponent is neither attacked nor named in the player's log"
        after = lab_state(client)
        assert (after["encounter"]["completed_rounds"], after["encounter"]["round_index"]) == (1, 2)
        torch = next(s for s in after["sources"] if s["source_id"] == "t1")
        assert (torch["state"], torch["remaining_seconds"]) == ("LIT", 3590), "a round burns ten seconds of the torch"
        assert after["audit"]["clean"] is True


def test_a_scripted_round_in_lab_3_carries_the_lit_lantern_with_its_bearer():
    app = demo_module().create_demo_app()
    with TestClient(app) as client:
        view = start(client, Fixture(TIME))
        before = lab_state(client)
        lantern = next(s for s in before["sources"] if s["source_id"] == "lantern")
        assert (lantern["where"], lantern["point_ft"]) == ("carried by Explorer 1", [60.0, 30.0])
        reply = declare(client, view, "Everyone fights what they can.")
        assert "Explorer 1 moves" in log_text(reply), "the lantern's carrier is out of reach, so the scripted planner advances"
        after = lab_state(client)
        lantern = next(s for s in after["sources"] if s["source_id"] == "lantern")
        bearer = next(c for c in after["combatants"] if c["actor_id"] == "exp-1")
        assert lantern["state"] == "LIT" and lantern["where"] == "carried by Explorer 1"
        assert lantern["point_ft"] == bearer["position_ft"] != [60.0, 30.0], "the light now stands where its bearer stands"
        assert lantern["remaining_seconds"] == 14390
        assert next(s for s in after["sources"] if s["source_id"] == "ground-torch")["point_ft"] == [10.0, 60.0], \
            "a torch lying on the ground stays exactly where it was"
        assert after["audit"]["clean"] is True


def test_a_scripted_round_in_lab_5_carries_the_lantern_forward_and_more_goblins_come_into_view():
    app = demo_module().create_demo_app()
    with TestClient(app) as client:
        view = start(client, Fixture(S25))
        before = lab_state(client)
        seen = lambda lab: [t for t in (f"goblin-{n}" for n in range(1, 7)) if any(
            r["visible"] and r["target_id"] == t and r["observer_id"] in ("alho", "evro", "sho-rembo") for r in lab["sight"])]
        assert seen(before) == ["goblin-1", "goblin-2"], "only two goblins stand inside the lantern's 30 ft"
        lantern = next(s for s in before["sources"] if s["source_id"] == "alho-lantern")
        assert (lantern["where"], lantern["point_ft"], lantern["remaining_seconds"]) == ("carried by Alho", [4.0, 0.0], 7200)
        reply = declare(client, view, "Everyone fights what they can see.")
        assert "Alho moves" in log_text(reply), "Alho is out of reach, so the scripted planner advances him with the lantern"
        after = lab_state(client)
        lantern = next(s for s in after["sources"] if s["source_id"] == "alho-lantern")
        alho = next(c for c in after["combatants"] if c["actor_id"] == "alho")
        assert lantern["state"] == "LIT" and lantern["point_ft"] == alho["position_ft"] != [4.0, 0.0]
        assert lantern["remaining_seconds"] == 7190, "a round burns ten seconds of oil"
        assert len(seen(after)) > len(seen(before)), "the light moved with its bearer and showed more of the room"
        assert after["audit"]["clean"] is True


def plan_for(row):
    body = json.dumps({"input": json.dumps({"request": {"operation": "HUMAN"}, "actors": [row]})})
    reply = demo_module().ScriptedPlanner()(body, "key", 1)
    return json.loads(reply["output"][0]["content"][0]["text"])["orders"][0]


def test_the_planner_only_ever_names_targets_the_engine_offered():
    row = {"actor_id": "exp-0", "options": [{"action": "HOLD", "weapon_ref": None, "targets": []},
                                            {"action": "ATTACK_MELEE", "weapon_ref": "sword", "targets": ["wild-0", "wild-1"]}]}
    order = plan_for(row)
    assert (order["action"], order["target_id"], order["weapon_ref"]) == ("ATTACK_MELEE", "wild-0", "sword")
    row["options"][1]["targets"] = []
    held = plan_for(row)
    assert (held["action"], held["target_id"]) == ("HOLD", None), "nothing offered means hold"


@pytest.mark.parametrize("name", ["DemoDice", "OfflineNarration", "ScriptedPlanner"])
def test_the_demo_pieces_are_plain_classes_with_no_side_effects_on_import(name):
    module = demo_module()
    assert isinstance(getattr(module, name), type)
