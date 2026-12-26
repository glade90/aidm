"""AIDM-DES-018.2.3 — the lighting UAT lab: selectable fixtures, referee state, controls and the leak audit.

Purpose: Prove that BON can exercise every lighting UAT item from five short, deterministic lab battles: the exact
         rim figures are present, the referee view shows the authoritative facts behind them, each control goes through
         the same engine entry point the game uses and is refused with the engine's own code, and the lab can never be
         used outside a reviewed UAT setup or to leak a hidden opponent into a player-facing payload.
Usage:   python -m pytest aidm/illumination/test/test_illumination_lab.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
"""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from aidm.combat.dice import FixedRollSource
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import (MISS, NamedOrders, OfferedOptionsTransport, PARTY_FIRST,
                                                       melee_scene, play)
from aidm.config import load_config
from aidm.illumination.lab import LAB_SCENARIOS, LabError, LightingLab, lighting_lab_fixtures
from aidm.illumination.test.lighting_support import lit_engine, lit_fixture, torch
from aidm.web.app import create_chat_app

FIXTURES = {f.fixture_id: f for f in lighting_lab_fixtures()}
RIM, MAGIC, TIME, INFRA, S25 = (FIXTURES[i] for i in ("lighting-lab-torch-rim-and-hands", "lighting-lab-magic-and-daylight",
                                                      "lighting-lab-time-fuel-and-sources", "lighting-lab-infravision",
                                                      "lighting-lab-s25-lantern-and-movement"))
DICE = (*PARTY_FIRST, *([MISS] * 60))


class StationaryHolds(NamedOrders):
    """The same scripted plan for a stationary fixture, whose orders carry no movement fields."""

    def __call__(self, body, key, timeout):
        ctx = json.loads(json.loads(body)["input"])
        self.contexts.append(ctx)
        human = ctx["request"]["operation"] == "HUMAN"
        orders = []
        for row in ctx["actors"]:
            ident, chosen = row["actor_id"], self.targets.get(row["actor_id"])
            who = "EXPLICIT" if human else "AGENT"
            if chosen is None:
                orders.append(order_dict(MovementOrder(ident, "HOLD", None, None, who, None, None,
                                                       tactical_reason="Guard current position."), movement_enabled=False))
                continue
            weapon = next(o for o in row["options"] if o["action"] == "ATTACK_MELEE")["weapon_ref"]
            orders.append(order_dict(MovementOrder(ident, "ATTACK_MELEE", weapon, chosen, who, None, None),
                                     movement_enabled=False))
        response = {"status": "PLAN", "orders": orders, "clarify_actor": None, "message": None}
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(response)}]}]}


def holds(fixture, **attacks):
    """A scripted plan in which every combatant simply holds its position, except the attacks named."""
    plan = {m.encounter_actor_id: None for m in fixture.definition.members}
    plan.update({k.replace("_", "-"): v for k, v in attacks.items()})
    return (StationaryHolds if fixture.profile.stationary_fixture else NamedOrders)(plan)


def lab_play(fixture):
    return play(fixture, None, holds(fixture), DICE)


def command(session, op, *, preview=False, sid="s1"):
    reply = session.client.post("/api/lighting-lab/command", json={"session_id": sid, "op": op, "preview": preview})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    return body["result"], body["lab"]


def light(session, kind, actor, source, to=None, *, preview=False):
    op = {"op": "LIGHT", "kind": kind, "actor_id": actor, "source_id": source}
    if to:
        op["to_actor_id"] = to
    return command(session, op, preview=preview)


def state(session):
    reply = session.client.get("/api/lighting-lab/state", params={"session_id": "s1"})
    assert reply.status_code == 200, reply.text
    return reply.json()["lab"]


def sight(lab, observer, target):
    row = next(r for r in lab["sight"] if r["observer_id"] == observer and r["target_id"] == target)
    return row


def source(lab, source_id):
    return next(s for s in lab["sources"] if s["source_id"] == source_id)


def combatant(lab, actor_id):
    return next(c for c in lab["combatants"] if c["actor_id"] == actor_id)


def seen_by_party(lab, target):
    party = {c["actor_id"] for c in lab["combatants"] if c["side"] == "party"}
    return any(r["visible"] for r in lab["sight"] if r["target_id"] == target and r["observer_id"] in party)


def resync(session):
    """A lab control moves the encounter's version; the page re-reads the view before the next declaration."""
    session.view = view_log(session)
    return session.view


def view_log(session):
    reply = session.client.post("/api/turn", json={"session_id": "s1", "combat": {
        "kind": "VIEW_LOG", "encounter_id": session.view["encounter_id"], "log_since_sequence": 0}})
    assert reply.status_code == 200, reply.text
    return reply.json()["combat"]


# ── The fixtures themselves ──────────────────────────────────────────────────

def test_five_selectable_labs_cover_every_uat_item_and_only_the_s25_lab_uses_the_campaign_names():
    fixtures = lighting_lab_fixtures()
    assert len(fixtures) == 5 and len({f.fixture_id for f in fixtures}) == 5
    for fixture in fixtures:
        assert fixture.fixture_id.startswith("lighting-lab-") and not fixture.fixture_id.startswith("b1")
        assert "lighting lab, UAT only" in fixture.label and fixture.status == "TEST_ONLY"
        assert fixture.lighting.scene.provenance == "UAT_FIXTURE"
        assert fixture.lighting.reference.origin == "MIGRATION_SEED_TEST_ONLY"
        names = [m.display_name for m in fixture.definition.members]
        if fixture.fixture_id == S25.fixture_id:
            assert names == ["Alho", "Evro", "Sho-Rembo", *(f"Goblin {n}" for n in range(1, 7))], names
        else:
            assert all(re.fullmatch(r"(Explorer|Creature) \d+", n) for n in names), names
    assert sorted({i for s in LAB_SCENARIOS for i in s.uat_items}) == list(range(1, 10))
    assert [bool(f.movement_allowances) for f in fixtures] == [False, False, True, False, True]


def ordinary_lit_battle():
    fixture, allowance = lit_fixture({"exp-0": (0.0, 0.0), "wild-0": (5.0, 0.0)}, sources=(torch("t1", holder="exp-0"),),
                                     party=1, foes=1)
    return fixture, allowance, NamedOrders({"exp-0": None, "wild-0": None})


def test_the_lab_is_off_for_an_ordinary_lit_fixture_unless_the_host_opted_in():
    fixture, allowance, plan = ordinary_lit_battle()
    with play(fixture, allowance, plan, DICE) as session:
        assert session.svc.has_lighting_lab is False
        assert session.svc.lighting_lab_engine("s1") is None and session.svc.lighting_lab_encounter("s1") is None
        reply = session.client.get("/api/lighting-lab/state", params={"session_id": "s1"})
        assert reply.status_code == 404 and "NO_LIGHTING_LAB_ENCOUNTER" not in reply.text, "the route does not exist"
        assert 'id="lighting-lab"' not in session.client.get("/chat").text


def test_when_the_host_opts_in_the_lab_drives_any_lit_battle_not_only_the_lab_fixtures():
    fixture, allowance, plan = ordinary_lit_battle()
    with play(fixture, allowance, plan, DICE, lighting_lab=True) as session:
        assert session.svc.has_lighting_lab is True
        assert session.svc.lighting_lab_engine("s1") is session.engine
        assert 'id="lighting-lab"' in session.client.get("/chat").text
        lab = state(session)
        assert lab["scenario"] is None and [s["source_id"] for s in lab["sources"]] == ["t1"], "no lab scenario text"
        assert lab["mode"]["current"] == "COMBAT" and lab["audit"]["clean"]
        result, lab = light(session, "EXTINGUISH", "exp-0", "t1")
        assert (result["accepted"], result["consumed_action"]) == (True, True)


def test_a_lab_cannot_drive_an_encounter_that_does_not_model_lighting():
    unlit, allowance = melee_scene(1, 1, {"exp-0": (0, 0), "wild-0": (4, 3)})
    with play(unlit, allowance, NamedOrders({"exp-0": None, "wild-0": None}), DICE, lighting_lab=True) as session:
        assert session.svc.has_lighting_lab is False, "no battle here models lighting"
        assert session.svc.lighting_lab_encounter("s1") is None
        with pytest.raises(LabError):
            LightingLab(session.engine)


def test_authoritative_rules_mode_refuses_the_lab_fixtures_altogether():
    with pytest.raises(ValueError, match="Authoritative rules"):
        CombatSessionService(whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(),
                             intent_policy=NarrationPolicy(), roll_source_factory=lambda: FixedRollSource((1,) * 20),
                             battle_fixtures=lighting_lab_fixtures(), require_authoritative_rules=True)


def test_a_session_whose_active_encounter_is_not_a_lab_battle_gets_no_lab():
    with lab_play(RIM) as session:
        assert session.svc.has_lighting_lab is True
        assert session.svc.lighting_lab_engine("s1") is not None
        assert session.svc.lighting_lab_engine("other") is None, "no encounter for that session"
        assert session.svc.lighting_lab_engine("") is None


def test_the_page_carries_the_panel_after_the_reserved_one_when_the_lab_is_enabled():
    with lab_play(RIM) as session:
        page = session.client.get("/chat")
        assert page.text.count('id="lighting-lab"') == 1 and "<!-- trusted lighting lab -->" not in page.text
        assert page.text.index('id="geo-reserved"') < page.text.index('id="lighting-lab"'), "after the reserved panel"
        assert f'value="{RIM.fixture_id}"' in page.text and "UAT only" in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert page.text.count('id="') == len(set(re.findall(r'id="([^"]+)"', page.text))), "ids stay unique"


@pytest.mark.parametrize("flag,expected", [("1", True), (None, False)])
def test_the_host_decides_whether_the_app_offers_the_lab(flag, expected):
    environ = {"AIDM_MODE": "test", **({"AIDM_LIGHTING_LAB": flag} if flag else {})}
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.round_agent import CombatRoundAgent
    managed = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key="test-only", model="configured-test-model", transport=OfferedOptionsTransport()))
    app = create_chat_app(settings=load_config(environ=environ), logger=FakeLogger(), intent_policy=managed)
    with TestClient(app) as client:
        page = client.get("/chat").text
        assert all((f'value="{fixture_id}"' in page) is expected for fixture_id in FIXTURES), "all five, or none"
        assert ('id="lighting-lab"' in page) is expected
        reply = client.get("/api/lighting-lab/state", params={"session_id": "s1"})
        assert reply.status_code == 404
        assert ("NO_LIGHTING_LAB_ENCOUNTER" in reply.text) is expected, "the route exists only when enabled"


def test_the_lab_flag_is_never_honoured_in_production():
    from aidm.config import ConfigError
    with pytest.raises(ConfigError, match="AIDM_LIGHTING_LAB"):
        load_config(environ={"AIDM_MODE": "production", "AIDM_LIGHTING_LAB": "1"})
    assert load_config(environ={"AIDM_MODE": "test"}).lighting_lab is False
    assert load_config(environ={"AIDM_MODE": "test", "AIDM_LIGHTING_LAB": "true"}).lighting_lab is True


# ── The referee view of each lab ─────────────────────────────────────────────

def test_lab_1_shows_the_exact_torch_rim_and_keeps_the_dark_foe_out_of_every_player_surface():
    with lab_play(RIM) as session:
        lab = state(session)
        assert lab["scenario"]["uat_items"] == [1, 5, 6, 8, 9]
        t1 = source(lab, "t1")
        assert (t1["state"], t1["emission"], t1["radius_ft"], t1["where"]) == ("LIT", "PHYSICAL", 30, "carried by Explorer 1")
        assert (t1["remaining_seconds"], t1["remaining_turns"]) == (3600, 6.0)
        near, rim, outside = (combatant(lab, i)["position_ft"] for i in ("wild-0", "wild-1", "wild-2"))
        assert [abs(((p[0] - 40) ** 2 + (p[1] - 10) ** 2) ** 0.5 - r) < 1e-9 for p, r in ((near, 8.0), (rim, 30.0))] == [True, True]
        assert 30.0 < ((outside[0] - 40) ** 2 + (outside[1] - 10) ** 2) ** 0.5 < 30.01
        assert all(sight(lab, f"exp-{i}", "wild-1")["visible"] and sight(lab, f"exp-{i}", "wild-1")["reason"] == "VISIBLE_LIT"
                   for i in range(4)), "exactly 30.0 ft is inside the inclusive radius"
        assert [sight(lab, f"exp-{i}", "wild-2")["visible"] for i in range(4)] == [False] * 4
        assert sight(lab, "exp-3", "wild-2")["reason"] == "NO_INFRAVISION", "clear line, adjacent, but unlit"
        assert sight(lab, "exp-3", "wild-2")["explanation"].startswith("Target is in the dark")
        assert lab["audit"] == {"hidden_foes": ["wild-2"], "surfaces": ["geoviewer_scene", "player_query_actors",
                                                                       "player_view", "public_transcript"],
                                "leaks": [], "clean": True}
        assert "migration seed (TEST_ONLY)" in lab["reference"]["note"]
        assert any("prompt registry" in line for line in lab["deferred"])
        assert [combatant(lab, f"exp-{i}")["hands"]["free"] for i in range(5)] == [1, 0, 1, 0, 0], \
            "free hands: a sword alone leaves one; a torch uses it; the axe or sword and shield leave none"


def test_lab_2_shows_fifteen_feet_for_the_spell_thirty_for_the_torch_and_separate_light_sources():
    with lab_play(MAGIC) as session:
        lab = state(session)
        spell = source(lab, "s1")
        assert (spell["emission"], spell["radius_ft"], spell["where"]) == ("MAGICAL", 15, "carried by Explorer 0")
        assert (spell["remaining_seconds"], spell["remaining_turns"]) == (7200, 12.0)
        assert sight(lab, "exp-2", "wild-0")["light_source_ids"] == ["s1"], "exactly 15.0 ft from the spell"
        assert sight(lab, "exp-3", "wild-1")["visible"] is False, "15.0078 ft is outside the spell"
        assert sight(lab, "exp-4", "wild-2")["light_source_ids"] == ["t1"], "20 ft: inside the torch, outside the spell"
        assert lab["environment"]["facts"] == {"FULL_DAYLIGHT": False}
        assert lab["audit"]["hidden_foes"] == ["wild-1"] and lab["audit"]["clean"]


def test_lab_3_shows_burn_budgets_in_turns_and_the_fuel_beside_the_empty_lantern():
    with lab_play(TIME) as session:
        lab = state(session)
        turns = {s["source_id"]: (s["state"], s["remaining_seconds"], s["remaining_turns"]) for s in lab["sources"]}
        assert turns == {"short": ("LIT", 25, 0.04), "lantern": ("LIT", 14400, 24.0), "ground-torch": ("LIT", 3600, 6.0),
                         "empty": ("EXHAUSTED", 0, 0.0)}
        assert source(lab, "ground-torch")["where"] == "on the ground" and lab["fuel_flasks"] == {"exp-2": 1}
        assert sorted(sight(lab, "exp-0", f"wild-{i}")["light_source_ids"] == ["short"] for i in range(1)) == [True]
        assert set(sight(lab, "exp-3", "wild-2")["light_source_ids"]) == {"short", "lantern"}, "an overlap of two lights"
        assert lab["audit"]["hidden_foes"] == []


def test_lab_4_shows_infravision_by_observer_with_the_range_decided_at_sixty_feet():
    with lab_play(INFRA) as session:
        lab = state(session)
        dwarf, human, elf = combatant(lab, "exp-0"), combatant(lab, "exp-1"), combatant(lab, "exp-3")
        assert (dwarf["vision_profile"], dwarf["infravision_ft"]) == ("DWARF", 60)
        assert (human["vision_profile"], human["infravision_ft"]) == ("HUMAN", None)
        assert (elf["vision_profile"], elf["infravision_ft"]) == ("ELF", 60)
        assert sight(lab, "exp-0", "wild-0")["basis"] == "INFRAVISION" and sight(lab, "exp-1", "wild-0")["visible"] is False
        assert sight(lab, "exp-0", "wild-2")["reason"] == "VISIBLE_INFRAVISION", "exactly 60.0 ft is in range"
        assert sight(lab, "exp-0", "wild-3")["reason"] == "INFRAVISION_OUT_OF_RANGE", "60.0078 ft is not"
        assert sight(lab, "exp-3", "wild-2")["reason"] == "INFRAVISION_OUT_OF_RANGE", "range is per observer"
        assert lab["audit"]["hidden_foes"] == ["wild-3"]


def test_lab_5_starts_like_s25_with_two_goblins_inside_the_lantern_and_four_in_the_dark():
    with lab_play(S25) as session:
        lab = state(session)
        lantern = source(lab, "alho-lantern")
        assert (lantern["state"], lantern["remaining_seconds"], lantern["remaining_turns"], lantern["where"]) == (
            "LIT", 7200, 12.0, "carried by Alho")
        assert lantern["known_to_party"] and lab["fuel_flasks"] == {"alho": 1}
        assert lab["clock"]["seconds"] == 12600 and lab["mode"]["current"] == "COMBAT"
        assert [seen_by_party(lab, f"goblin-{n}") for n in range(1, 7)] == [True, True, False, False, False, False]
        assert lab["audit"]["hidden_foes"] == [f"goblin-{n}" for n in range(3, 7)] and lab["audit"]["clean"]
        assert {sight(lab, o, "goblin-1")["light_source_ids"][0] for o in ("alho", "evro", "sho-rembo")} == {"alho-lantern"}
        alho, evro, sho = (combatant(lab, i) for i in ("alho", "evro", "sho-rembo"))
        assert alho["hands"] == {"available": 2, "taken_by_equipment": 1, "taken_by_carried_lights": 1, "free": 0}
        assert (evro["hands"]["free"], sho["hands"]["free"]) == (0, 0), "a sword and a shield leave no hand for a light"
        assert (alho["equipment"], evro["equipment"], sho["equipment"]) == (
            ["Flail"], ["Longsword", "Ordinary shield"], ["Handaxe", "Ordinary shield"])
        assert (alho["vision_profile"], sho["vision_profile"], combatant(lab, "goblin-1")["vision_profile"]) == (
            "HUMAN", "HALFLING", "GOBLIN")
        assert [c["actor_id"] for c in lab["combatants"] if c["name"] in ("Alho", "Evro", "Sho-Rembo")] == [
            "alho", "evro", "sho-rembo"]


def without_the_flail_assumption(fixture):
    """The same Lab 5 battle with the scene's reviewed weapon-hands assumption removed."""
    scene = fixture.lighting.scene
    bare = type(scene)(scene.scene_ref, scene.ambient, scene.sources, scene.fuel_flasks, scene.actors, scene.provenance)
    return type(fixture)(fixture.fixture_id, fixture.definition, fixture.dice, fixture.profile,
                         initial_game_seconds=fixture.initial_game_seconds,
                         lighting=type(fixture.lighting)(bare, fixture.lighting.reference),
                         movement_allowances=fixture.movement_allowances)


def test_lab_5_the_flail_takes_one_hand_only_by_the_reviewed_assumption_and_the_scene_says_so():
    scene = S25.lighting.scene
    assert scene.weapon_hands_assumed == (("flail", 1),) and scene.provenance == "UAT_FIXTURE"
    assert "reviewed house assumption" in LAB_SCENARIOS[-1].purpose
    with lab_play(S25) as session:
        dropped, lab = light(session, "DROP", "alho", "alho-lantern")
        assert dropped["accepted"] and combatant(lab, "alho")["hands"]["free"] == 1
        taken, lab = light(session, "PICK_UP", "alho", "alho-lantern")
        assert (taken["accepted"], taken["code"]) == (True, "OK"), "with the assumption the free hand is established"
    with lab_play(without_the_flail_assumption(S25)) as session:
        lab = state(session)
        assert combatant(lab, "alho")["hands"] == {"available": 2, "taken_by_equipment": None,
                                                   "taken_by_carried_lights": 1, "free": None}
        dropped, lab = light(session, "DROP", "alho", "alho-lantern")
        assert dropped["accepted"], "putting a light down needs no free hand"
        taken, lab = light(session, "PICK_UP", "alho", "alho-lantern")
        assert (taken["accepted"], taken["code"]) == (False, "HANDS_UNKNOWN"), "unknown hands fail closed"
        assert source(lab, "alho-lantern")["where"] == "on the ground"


def test_lab_5_refuelling_the_half_burnt_lantern_spends_the_one_flask_and_not_a_drop_more():
    with lab_play(S25) as session:
        result, _ = command(session, {"op": "MODE", "mode": "EXPLORATION"})
        assert (result["accepted"], result["code"]) == (True, "OK")
        lit, _ = light(session, "REFUEL", "alho", "alho-lantern")
        assert (lit["accepted"], lit["code"]) == (False, "SOURCE_LIT"), "put it out before filling it"
        out, lab = light(session, "EXTINGUISH", "alho", "alho-lantern")
        assert (out["accepted"], out["consumed_action"]) == (True, False), "exploration spends no combat action"
        assert source(lab, "alho-lantern")["remaining_seconds"] == 7200, "putting it out pauses the oil"
        assert lab["audit"]["hidden_foes"] == [f"goblin-{n}" for n in range(1, 7)], "no light, no sight of any goblin"
        filled, lab = light(session, "REFUEL", "alho", "alho-lantern")
        assert (filled["accepted"], filled["code"]) == (True, "OK")
        assert source(lab, "alho-lantern")["remaining_seconds"] == 14400 and source(lab, "alho-lantern")["remaining_turns"] == 24.0
        assert lab["fuel_flasks"] == {}, "exactly one flask was spent: the stock row is gone"
        again, lab = light(session, "REFUEL", "alho", "alho-lantern")
        assert (again["accepted"], again["code"]) == (False, "ALREADY_FULL"), "a full lantern wastes no fuel"
        assert lab["fuel_flasks"] == {} and source(lab, "alho-lantern")["remaining_seconds"] == 14400
        relit, lab = light(session, "IGNITE", "alho", "alho-lantern")
        assert (relit["accepted"], relit["code"]) == (True, "OK") and source(lab, "alho-lantern")["state"] == "LIT"
        assert [seen_by_party(lab, f"goblin-{n}") for n in range(1, 7)] == [True, True, False, False, False, False]
        assert lab["audit"]["clean"]


def test_lab_5_in_combat_every_light_action_spends_the_round_action_and_a_dropped_lantern_stays_where_it_fell():
    with lab_play(S25) as session:
        dropped, lab = light(session, "DROP", "alho", "alho-lantern")
        assert (dropped["accepted"], dropped["consumed_action"]) == (True, False), "dropping is free at the round boundary"
        assert source(lab, "alho-lantern")["where"] == "on the ground" and source(lab, "alho-lantern")["point_ft"] == [4.0, 0.0]
        assert [seen_by_party(lab, f"goblin-{n}") for n in range(1, 7)] == [True, True, False, False, False, False], \
            "a lit lantern on the floor lights the same ring"
        out, lab = light(session, "EXTINGUISH", "alho", "alho-lantern")
        assert (out["accepted"], out["consumed_action"]) == (True, True), "putting it out costs the round action"
        taken, lab = light(session, "PICK_UP", "alho", "alho-lantern")
        assert (taken["accepted"], taken["code"]) == (False, "ACTION_ALREADY_USED"), "one light action a round"
        far, lab = light(session, "PICK_UP", "evro", "alho-lantern")
        assert not far["accepted"] and far["code"] in ("NO_ACCESS", "HANDS_FULL"), "Evro has no hand and no reach"
        assert lab["audit"]["clean"]


# ── The controls ─────────────────────────────────────────────────────────────

def test_putting_out_the_torch_recomputes_visibility_at_once_and_pauses_its_burn_budget():
    with lab_play(RIM) as session:
        before = state(session)
        result, lab = light(session, "EXTINGUISH", "exp-1", "t1")
        assert (result["accepted"], result["code"], result["consumed_action"]) == (True, "OK", True)
        assert source(lab, "t1")["state"] == "UNLIT" and source(lab, "t1")["remaining_seconds"] == 3600
        assert lab["audit"]["hidden_foes"] == ["wild-0", "wild-1", "wild-2"], "every foe was lit by that torch alone"
        assert lab["encounter"]["state_version"] > before["encounter"]["state_version"]
        assert lab["clock"]["ledger_version"] > before["clock"]["ledger_version"]
        shown = view_log(session)
        assert not [c for c in shown["geoviewer"]["combatants"] if c["actor_id"].startswith("wild")], "the party sees none"
        assert shown["next_decision"]["allowed_targets"] == []
        assert lab["audit"]["clean"]
        result, lab = light(session, "IGNITE", "exp-1", "t1")
        assert (result["accepted"], result["code"]) == (False, "ACTION_ALREADY_USED"), "one action a round"


def test_a_preview_answers_exactly_as_the_command_would_and_changes_nothing():
    with lab_play(RIM) as session:
        before = state(session)
        result, lab = light(session, "EXTINGUISH", "exp-1", "t1", preview=True)
        assert (result["preview"], result["accepted"], result["consumed_action"]) == (True, True, True)
        assert lab == before, "not even a version number moved"
        refused, lab = light(session, "PICK_UP", "exp-3", "spare-b", preview=True)
        assert (refused["accepted"], refused["code"]) == (False, "HANDS_FULL") and lab == before


def test_hand_occupancy_is_enforced_with_no_silent_weapon_switch():
    with lab_play(RIM) as session:
        refused, lab = light(session, "PICK_UP", "exp-3", "spare-b")
        assert (refused["accepted"], refused["code"]) == (False, "HANDS_FULL"), "a two-handed axe leaves no hand"
        assert source(lab, "spare-b")["where"] == "on the ground"
        refused, lab = light(session, "TRANSFER", "exp-1", "t1", "exp-4")
        assert (refused["accepted"], refused["code"]) == (False, "HANDS_FULL"), "sword and shield, plus a torch, is three"
        assert refused["message"].startswith("Receiver:")
        assert combatant(lab, "exp-4")["equipment"] == ["Longsword", "Ordinary shield"], "nothing was unequipped"
        refused, lab = light(session, "TRANSFER", "exp-1", "t1", "exp-2")
        assert (refused["accepted"], refused["code"]) == (False, "NO_ACCESS"), "30 ft away is out of reach"
        assert source(lab, "t1")["where"] == "carried by Explorer 1", "every refusal left the torch where it was"
        assert lab["actions_used_this_round"] == {}, "and spent nobody's action"


def test_a_free_hand_may_take_a_torch_from_the_ground_for_the_round_action():
    with lab_play(RIM) as session:
        result, lab = light(session, "PICK_UP", "exp-2", "spare-a")
        assert (result["accepted"], result["consumed_action"]) == (True, True)
        assert source(lab, "spare-a")["where"] == "carried by Explorer 2" and source(lab, "spare-a")["state"] == "UNLIT"
        assert combatant(lab, "exp-2")["hands"]["free"] == 0
        again, lab = light(session, "IGNITE", "exp-2", "spare-a")
        assert (again["accepted"], again["code"]) == (False, "ACTION_ALREADY_USED"), "no extra action, no free lighting"


def test_a_dropped_burning_torch_keeps_lighting_from_the_ground_and_costs_no_action():
    with lab_play(RIM) as session:
        result, lab = light(session, "DROP", "exp-1", "t1")
        assert (result["accepted"], result["consumed_action"]) == (True, False), "voluntary drop is free"
        t1 = source(lab, "t1")
        assert (t1["state"], t1["where"], t1["point_ft"]) == ("LIT", "on the ground", [40.0, 10.0])
        assert combatant(lab, "exp-1")["hands"]["free"] == 1 and combatant(lab, "exp-1")["carried"] == []
        assert [seen_by_party(lab, f"wild-{i}") for i in range(3)] == [True, True, False], "the lit area did not move"
        blocked, lab = light(session, "PICK_UP", "exp-4", "t1")
        assert (blocked["accepted"], blocked["code"]) == (False, "HANDS_FULL"), "no sword, shield and lit torch"
        picked, lab = light(session, "PICK_UP", "exp-0", "t1")
        assert (picked["accepted"], picked["consumed_action"]) == (True, True), "picking up costs the action"
        assert source(lab, "t1")["where"] == "carried by Explorer 0" and lab["actions_used_this_round"]["exp-0"]


def test_handing_the_torch_over_needs_a_free_hand_in_reach_and_costs_the_action():
    with lab_play(RIM) as session:
        result, lab = light(session, "TRANSFER", "exp-1", "t1", "exp-0")
        assert (result["accepted"], result["consumed_action"]) == (True, True)
        assert source(lab, "t1")["where"] == "carried by Explorer 0"
        assert combatant(lab, "exp-0")["hands"]["taken_by_carried_lights"] == 1
        assert [sight(lab, "exp-1", f"wild-{i}")["visible"] for i in range(2)] == [True, True]


def test_a_refused_or_malformed_control_changes_nothing():
    with lab_play(RIM) as session:
        before = state(session)
        for op in ({"op": "LIGHT", "kind": "EXTINGUISH", "actor_id": "exp-2", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "IGNITE", "actor_id": "exp-1", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "DROP", "actor_id": "exp-0", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "PICK_UP", "actor_id": "wild-0", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "EXTINGUISH", "actor_id": "exp-1", "source_id": "nope"},
                   {"op": "LIGHT", "kind": "EXTINGUISH", "actor_id": "nobody", "source_id": "t1"}):
            result, lab = command(session, op)
            assert result["accepted"] is False and result["code"] not in ("OK", ""), result
            assert lab == before, op
        for op in ({"op": "FLY"}, {"op": "LIGHT", "kind": "BREAK", "actor_id": "exp-1", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "TRANSFER", "actor_id": "exp-1", "source_id": "t1"},
                   {"op": "LIGHT", "kind": "DROP", "actor_id": "exp-1", "source_id": "t1", "to_actor_id": "exp-0"},
                   {"op": "AMBIENT", "ambient": "TWILIGHT"}, {"op": "LIGHT", "kind": "DROP", "source_id": "t1"}):
            result, lab = command(session, op)
            assert (result["accepted"], result["code"]) == (False, "INVALID_CONTROL"), op
            assert lab == before


def test_daylight_is_an_environment_fact_apart_from_every_light_and_comes_and_goes_with_the_switch():
    with lab_play(MAGIC) as session:
        assert state(session)["environment"]["facts"] == {"FULL_DAYLIGHT": False}, "lit lights are not daylight"
        before = state(session)
        result, lab = command(session, {"op": "AMBIENT", "ambient": "DAYLIGHT"})
        assert (result["accepted"], result["code"]) == (True, "OK")
        assert lab["environment"]["ambient"] == "DAYLIGHT" and lab["environment"]["facts"] == {"FULL_DAYLIGHT": True}
        assert lab["encounter"]["state_version"] > before["encounter"]["state_version"]
        assert sight(lab, "exp-3", "wild-1")["reason"] == "VISIBLE_DAYLIGHT" and lab["audit"]["hidden_foes"] == []
        assert source(lab, "s1")["radius_ft"] == 15, "the spell's rule radius is unchanged by daylight"
        result, lab = command(session, {"op": "AMBIENT", "ambient": "DAYLIGHT"})
        assert (result["accepted"], result["code"]) == (True, "UNCHANGED") and lab["encounter"]["state_version"] \
            == state(session)["encounter"]["state_version"]
        result, lab = command(session, {"op": "AMBIENT", "ambient": "DARKNESS"})
        assert lab["environment"]["facts"] == {"FULL_DAYLIGHT": False} and lab["audit"]["hidden_foes"] == ["wild-1"]
        assert lab["audit"]["clean"]


def test_exploration_turns_burn_the_lights_by_game_time_and_the_lantern_outlasts_the_torch():
    with lab_play(TIME) as session:
        start = state(session)["clock"]["seconds"]
        refused, _ = command(session, {"op": "EXPLORATION_TURN"})
        assert (refused["accepted"], refused["code"]) == (False, "TIME_NOT_ALLOWED_IN_MODE"), "combat rules rule time out"
        result, _ = command(session, {"op": "MODE", "mode": "EXPLORATION"})
        assert (result["accepted"], result["code"]) == (True, "OK")
        result, lab = command(session, {"op": "EXPLORATION_TURN"})
        assert (result["accepted"], result["code"]) == (True, "OK") and "1 light source(s) burnt out" in result["message"]
        assert lab["clock"]["seconds"] == start + 600, "ten minutes on the GameClock, never the wall clock"
        left = {s["source_id"]: (s["state"], s["remaining_seconds"]) for s in lab["sources"]}
        assert left == {"short": ("EXHAUSTED", 0), "lantern": ("LIT", 13800), "ground-torch": ("LIT", 3000),
                        "empty": ("EXHAUSTED", 0)}, "unlit and spent sources do not burn"
        assert lab["audit"]["hidden_foes"] == ["wild-0"], "the foe the short torch alone lit is now in the dark"
        for _ in range(5):
            result, lab = command(session, {"op": "EXPLORATION_TURN"})
        left = {s["source_id"]: (s["state"], s["remaining_seconds"], s["remaining_turns"]) for s in lab["sources"]}
        assert left["ground-torch"] == ("EXHAUSTED", 0, 0.0), "a torch lasts six turns"
        assert left["lantern"] == ("LIT", 10800, 18.0), "a flask of oil lasts twenty-four"
        assert lab["clock"]["seconds"] == start + 3600 and lab["audit"]["clean"]


def test_refuelling_spends_one_flask_once_and_lighting_the_lantern_needs_the_next_action():
    with lab_play(TIME) as session:
        preview, _ = light(session, "REFUEL", "exp-2", "empty", preview=True)
        assert preview["accepted"] is True
        result, lab = light(session, "REFUEL", "exp-2", "empty")
        assert (result["accepted"], result["consumed_action"]) == (True, True)
        assert (source(lab, "empty")["state"], source(lab, "empty")["remaining_seconds"]) == ("UNLIT", 14400)
        assert lab["fuel_flasks"] == {}, "the flask is spent: no duplicated fuel"
        same_round, lab = light(session, "IGNITE", "exp-2", "empty")
        assert (same_round["accepted"], same_round["code"]) == (False, "ACTION_ALREADY_USED"), "one action a round"
        resync(session)
        session.say("Everyone holds position.")
        again, lab = light(session, "REFUEL", "exp-2", "empty")
        assert (again["accepted"], again["code"]) == (False, "ALREADY_FULL"), "a full lantern wastes no oil"
        lit, lab = light(session, "IGNITE", "exp-2", "empty")
        assert (lit["accepted"], lit["consumed_action"]) == (True, True)
        assert (source(lab, "empty")["state"], source(lab, "empty")["remaining_seconds"]) == ("LIT", 14400)


def test_a_whole_round_in_the_dark_lets_nobody_attack_the_unseen_and_the_unseen_still_strike():
    """Independent combatants with no legal visible target hold; the dark foe still strikes the lit man beside it."""
    plan = holds(RIM, exp_0="wild-0")
    with play(RIM, None, plan, DICE) as session:
        session.say("Explorer 0 attacks the nearest creature.")
        lab = state(session)
        assert (lab["encounter"]["completed_rounds"], lab["encounter"]["round_index"]) == (1, 2)
        attacks = sorted((e.actor_id, e.details["target_id"]) for e in session.engine.journal() if e.kind == "MELEE_RESOLVED")
        assert attacks == [("exp-0", "wild-0"), ("exp-2", "wild-1"), ("exp-4", "wild-0"), ("wild-0", "exp-0"),
                           ("wild-2", "exp-3")], "lit foes in contact are fought; nobody swings at the unseen"
        # Explorer 3 stands beside the dark foe with a clear line and held; the dark foe struck Explorer 3 (lit) anyway.
        # Creature 1 stands in the torchlight, so its own infravision is off and it cannot see Explorer 2 in the dark.
        assert source(lab, "t1")["remaining_seconds"] == 3590, "the round burnt ten seconds of the torch"
        said = " ".join(e["text"] for e in view_log(session)["new_log_entries"])
        assert "Creature 2" not in said and lab["audit"]["clean"]


def test_time_and_light_commands_follow_the_declaration_boundary_through_a_real_round():
    with lab_play(TIME) as session:
        session.say("Everyone holds position.")
        lab = state(session)
        assert lab["encounter"]["completed_rounds"] == 1 and lab["encounter"]["round_index"] == 2
        assert source(lab, "short")["remaining_seconds"] == 15, "a combat round burns ten seconds"
        assert lab["actions_used_this_round"] == {}, "the one-action allowance is per round"
        result, lab = command(session, {"op": "EXPLORATION_TURN"})
        assert (result["accepted"], result["code"]) == (False, "TIME_NOT_ALLOWED_IN_MODE"), "the fight is on: combat rules"
        assert lab["mode"]["current"] == "COMBAT" and lab["mode"]["choosable"] is False
        result, lab = light(session, "EXTINGUISH", "exp-0", "short")
        assert (result["accepted"], result["consumed_action"]) == (True, True)
        assert source(lab, "short")["remaining_seconds"] == 15, "putting it out pauses the budget"


def test_the_referee_chooses_the_game_mode_only_before_the_first_round_and_the_panel_says_so():
    with lab_play(TIME) as session:
        lab = state(session)
        assert lab["mode"]["current"] == "COMBAT" and lab["mode"]["choosable"] is True
        assert lab["mode"]["modes"] == ["EXPLORATION", "ENCOUNTER", "COMBAT"] and lab["mode"]["basis"] == "HOUSE_ASSUMPTION"
        previewed, after = command(session, {"op": "MODE", "mode": "EXPLORATION"}, preview=True)
        assert previewed["accepted"] is True and after == lab, "a preview changes nothing"
        for bad in ({"op": "MODE", "mode": "SIEGE"}, {"op": "MODE"}):
            refused, after = command(session, bad)
            assert (refused["accepted"], refused["code"]) == (False, "INVALID_CONTROL") and after == lab
        result, lab = command(session, {"op": "MODE", "mode": "ENCOUNTER"})
        assert (result["accepted"], result["code"], lab["mode"]["current"]) == (True, "OK", "ENCOUNTER")
        resync(session)
        session.say("Everyone holds position.")
        lab = state(session)
        assert lab["mode"]["current"] == "COMBAT" and lab["mode"]["choosable"] is False, "round one is always combat"
        result, lab = command(session, {"op": "MODE", "mode": "EXPLORATION"})
        assert (result["accepted"], result["code"]) == (False, "MODE_REFUSED") and lab["mode"]["current"] == "COMBAT"


def test_light_time_and_mode_changes_in_the_lab_never_leave_a_combat_restriction_behind():
    """BON's UAT defect: a light action spent at the boundary, exploration time passed, then ACTION_ALREADY_USED."""
    with lab_play(TIME) as session:
        spent, lab = light(session, "EXTINGUISH", "exp-1", "lantern")
        assert (spent["accepted"], spent["consumed_action"]) == (True, True)
        assert lab["actions_used_this_round"] == {"exp-1": "EXTINGUISH"}
        blocked, _ = light(session, "IGNITE", "exp-1", "lantern")
        assert (blocked["accepted"], blocked["code"]) == (False, "ACTION_ALREADY_USED"), "combat: one action a round"
        command(session, {"op": "MODE", "mode": "EXPLORATION"})
        turn, lab = command(session, {"op": "EXPLORATION_TURN"})
        assert turn["accepted"] is True and lab["actions_used_this_round"] == {}, "time passed: no allowance survives"
        relit, lab = light(session, "IGNITE", "exp-1", "lantern")
        assert (relit["accepted"], relit["code"], relit["consumed_action"]) == (True, "OK", False)
        out, lab = light(session, "EXTINGUISH", "exp-1", "lantern")
        assert (out["accepted"], out["consumed_action"]) == (True, False), "exploration has no action budget at all"
        command(session, {"op": "MODE", "mode": "COMBAT"})
        back, lab = light(session, "IGNITE", "exp-1", "lantern")
        assert (back["accepted"], back["consumed_action"]) == (True, True), "a fresh combat allowance at the new second"
        again, _ = light(session, "EXTINGUISH", "exp-1", "lantern")
        assert (again["accepted"], again["code"]) == (False, "ACTION_ALREADY_USED")


def test_lighting_the_torch_switches_the_dwarfs_infravision_off_and_putting_it_out_restores_it():
    with lab_play(INFRA) as session:
        assert sight(state(session), "exp-0", "wild-2")["visible"] is True
        result, lab = light(session, "IGNITE", "exp-2", "t1")
        assert (result["accepted"], result["consumed_action"]) == (True, True)
        dwarf = combatant(lab, "exp-0")
        assert (dwarf["standing_in_light"], dwarf["infravision_usable_now"]) == (True, False)
        assert sight(lab, "exp-0", "wild-2")["reason"] == "INFRAVISION_BLOCKED_BY_LIGHT", "same range, but in light"
        assert seen_by_party(lab, "wild-2") is False
        assert sight(lab, "exp-1", "wild-0")["visible"] and sight(lab, "exp-0", "wild-0")["reason"] == "VISIBLE_LIT"
        resync(session)
        session.say("Everyone holds position.")
        result, lab = light(session, "EXTINGUISH", "exp-2", "t1")
        assert result["accepted"] is True, result
        assert sight(lab, "exp-0", "wild-2")["reason"] == "VISIBLE_INFRAVISION"
        assert combatant(lab, "exp-0")["infravision_usable_now"] is True


# ── Safety of the surface itself ─────────────────────────────────────────────

def test_the_leak_audit_would_catch_a_player_surface_that_named_a_hidden_foe(monkeypatch):
    with lab_play(RIM) as session:
        assert state(session)["audit"]["clean"] is True
        real = session.engine.player_view
        monkeypatch.setattr(session.engine, "player_view", lambda *a, **k: {**real(*a, **k), "oops": "Creature 2 lurks"})
        audit = state(session)["audit"]
        assert audit["clean"] is False and audit["leaks"] == [{"surface": "player_view", "actor_id": "wild-2"}]
        monkeypatch.setattr(session.engine, "geoviewer_scene", lambda *a, **k: {"x": "wild-2"})
        assert {leak["surface"] for leak in state(session)["audit"]["leaks"]} == {"player_view", "geoviewer_scene"}


def test_referee_only_facts_never_reach_the_player_route():
    with lab_play(RIM) as session:
        light(session, "DROP", "exp-1", "t1")
        shown = str(view_log(session))
        for key in ("known_to_sides", "ever_extinguished", "expires_at", "reference_identity", "hidden_foes",
                    "scene_provenance", "UAT_FIXTURE", "Creature 2", "wild-2"):
            assert key not in shown, key


def test_the_lab_routes_reject_bad_input_before_touching_the_encounter():
    with lab_play(RIM) as session:
        before = state(session)
        good = {"session_id": "s1", "op": {"op": "AMBIENT", "ambient": "DAYLIGHT"}}
        post = session.client.post
        assert post("/api/lighting-lab/command", content=b"not json").status_code == 400
        assert post("/api/lighting-lab/command", json=[1, 2]).status_code == 400
        assert post("/api/lighting-lab/command", json={**good, "extra": 1}).status_code == 400
        assert post("/api/lighting-lab/command", json={**good, "preview": "yes"}).status_code == 400
        assert post("/api/lighting-lab/command", json={**good, "op": {"op": "AMBIENT", "ambient": "DAYLIGHT", "x": "y"}}).status_code == 400
        assert post("/api/lighting-lab/command", json={**good, "op": {"op": "AMBIENT", "ambient": 3}}).status_code == 400
        assert post("/api/lighting-lab/command", json={**good, "op": {"op": "AMBIENT", "ambient": "D" * 81}}).status_code == 400
        assert post("/api/lighting-lab/command", content=b"{" + b" " * 5000 + b"}").status_code == 413
        for sid in ("nope", "../s1", "s1 ", "", "s" * 90):
            assert post("/api/lighting-lab/command", json={**good, "session_id": sid}).status_code == 404, sid
            assert session.client.get("/api/lighting-lab/state", params={"session_id": sid}).status_code == 404, sid
        assert session.client.put("/api/lighting-lab/state").status_code == 405
        assert state(session) == before, "nothing above reached the engine"
        reply = session.client.get("/api/lighting-lab/state", params={"session_id": "s1"})
        assert reply.headers["cache-control"] == "no-store" and reply.headers["x-content-type-options"] == "nosniff"
        assert session.client.get("/aidm/api/lighting-lab/state", params={"session_id": "s1"}).json() == reply.json()


def test_the_lab_never_runs_against_an_engine_it_does_not_recognise():
    engine = lit_engine(*lit_fixture({"exp-0": (0.0, 0.0), "wild-0": (5.0, 0.0)}, sources=(torch("t1", holder="exp-0"),),
                                     party=1, foes=1))
    with pytest.raises(LabError):
        LightingLab(engine)
    with pytest.raises(LabError):
        LightingLab(object())
