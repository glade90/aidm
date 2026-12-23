"""AIDM-DES-018.2.3 — no omniscience: what the player, the GeoGraph scene and the model packet may be told.

Purpose: Prove that an opponent the party cannot see is absent from every player-facing payload as DATA (not hidden
         by styling), that the model's planning packet carries authoritative lighting facts for each side without
         listing unseen opponents, that light sources are projected only to the side that carries, sees or knows
         them, that read-only queries never change the encounter, and that a scene with missing or unknown light
         facts is refused at construction rather than guessed.
Usage:   python -m pytest aidm/illumination/test/test_illumination_privacy.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
            2026-12-23 COSTA — an unseen foe's landed blow is now told as damage without an attacker (BON, 23 Dec).

Names are generic ("Explorer N" for the party, "Creature N" for the opposition); the tests never depend on who a
combatant is, only on where it stands and what light reaches it.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from aidm.combat.engine import CombatError
from aidm.combat.test.test_target_reassessment import DMG1, HIT, MISS, NamedOrders, PARTY_FIRST, play
from aidm.illumination.ledger import CommandKind, LightCommand
from aidm.illumination.test.lighting_support import light_spell, lit_engine, lit_fixture, torch
from aidm.illumination.test.test_illumination_engine import authority, command, party_sees, room, sees
from aidm.meta.geoviewer_view import GeoViewerView


def mentions(payload, ident: str, name: str) -> list[str]:
    """Every way a combatant could leak into a serialised payload: its id or its display name (whole words only)."""
    text = json.dumps(payload, default=str)
    found = []
    if re.search(rf"(?<![\w-]){re.escape(ident)}(?![\w-])", text):
        found.append(ident)
    if re.search(rf"\b{re.escape(name)}\b", text):
        found.append(name)
    return found


# One dark room, one party torch: the first foe is lit by it, the second stands far outside every light.
LIT_AND_UNLIT = {"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0), "wild-1": (60.0, 0.0)}
# Two foes: the first is lit by the party's Light spell; the second stands next to a party member who has no light.
ATTACKED_IN_THE_DARK = {"exp-0": (0.0, 0.0), "exp-1": (40.0, 0.0), "wild-0": (5.0, 0.0), "wild-1": (45.0, 0.0)}


def lit_and_unlit():
    return lit_fixture(LIT_AND_UNLIT, sources=(torch("t1", holder="exp-1"),), human=("exp-0",))


def attacked_in_the_dark():
    return lit_fixture(ATTACKED_IN_THE_DARK, sources=(light_spell("s1", anchor="exp-0"),), human=("exp-0", "exp-1"))


ORDERS = {"exp-0": "wild-0", "exp-1": None, "wild-0": "exp-0", "wild-1": "exp-1"}
UNSEEN_ATTACK_DICE = (*PARTY_FIRST, MISS, MISS, HIT, DMG1, *([MISS] * 40))


# ── The player's view of the encounter ───────────────────────────────────────

def test_the_start_view_names_only_the_foe_the_party_can_see():
    fixture, allowance = lit_and_unlit()
    with play(fixture, allowance, NamedOrders(ORDERS), (*PARTY_FIRST, *([MISS] * 40))) as session:
        view = session.view
        assert mentions(view, "wild-0", "Creature 0") == ["wild-0", "Creature 0"], "the lit foe is shown"
        assert mentions(view, "wild-1", "Creature 1") == [], "the foe outside every light appears nowhere"
        assert view["next_decision"]["allowed_targets"] == ["wild-0"]


def test_the_geoviewer_scene_has_no_roster_row_relation_or_light_for_the_unseen_foe():
    fixture, allowance = lit_and_unlit()
    with play(fixture, allowance, NamedOrders(ORDERS), (*PARTY_FIRST, *([MISS] * 40))) as session:
        scene = session.view["geoviewer"]
        assert [c["actor_id"] for c in scene["combatants"] if c["actor_id"].startswith("wild")] == ["wild-0"]
        assert mentions(scene, "wild-1", "Creature 1") == []
        assert {t["actor_id"] for row in scene["relations"] for t in row["targets"]} <= {"exp-0", "exp-1", "wild-0"}
        GeoViewerView.model_validate(scene)
        assert [s["source_id"] for s in scene["illumination"]["sources"]] == ["t1"]


def test_the_data_is_absent_not_styled_away_so_no_field_anywhere_carries_the_hidden_identity():
    """Walk every key and value of the reply: the hidden foe's id and name occur in none of them."""
    fixture, allowance = attacked_in_the_dark()
    with play(fixture, allowance, NamedOrders(ORDERS), UNSEEN_ATTACK_DICE) as session:
        reply = session.say("Explorer 0 attacks the creature; Explorer 1 holds.")
        assert mentions(reply, "wild-1", "Creature 1") == []
        assert mentions(session.view, "wild-1", "Creature 1") == []
        assert mentions(session.engine.player_view(), "wild-1", "Creature 1") == []
        assert mentions(session.engine.player_query_actors(), "wild-1", "Creature 1") == []
        assert mentions(session.engine.public_transcript(), "wild-1", "Creature 1") == []
        assert mentions([e.public_message for e in session.engine.journal() if e.public_message], "wild-1", "Creature 1") == []


def test_an_unseen_foes_attack_is_never_attributed_but_the_damage_it_did_is_told_and_the_attack_stays_private():
    """23 Dec: the attack itself is still never narrated as Creature 1's; only the party's loss is told, without a name."""
    fixture, allowance = attacked_in_the_dark()
    with play(fixture, allowance, NamedOrders(ORDERS), UNSEEN_ATTACK_DICE) as session:
        reply = session.say("Explorer 0 attacks the creature; Explorer 1 holds.")
        hp = {row["actor_id"]: row["hp_current"] for row in reply["combat"]["party_status"]}
        assert hp["exp-1"] < hp["exp-0"] + 1 and hp["exp-1"] == 7, "the blow was real: the party is not shielded from harm"
        private = [e for e in session.engine.journal() if e.kind == "MELEE_RESOLVED" and e.actor_id == "wild-1"]
        assert len(private) == 1 and private[0].public_message is None, "the authoritative journal still records the attack"
        lines = [e["text"] for e in reply["combat"]["new_log_entries"]]
        assert "Explorer 0 misses Creature 0 using Longsword" in lines, "what the party can see is narrated normally"
        about_explorer_1 = [t for t in lines if "Explorer 1" in t and "holds" not in t and "awaits" not in t]
        assert about_explorer_1 == ["An unseen attacker hits Explorer 1 for 1 damage"], lines
        assert not mentions(lines, "wild-1", "Creature 1"), "the damage is told; who dealt it is not"


# ── The model's planning packet ──────────────────────────────────────────────

def test_the_party_packet_carries_lighting_facts_for_each_member_and_never_lists_the_unseen_foe():
    fixture, allowance = attacked_in_the_dark()
    transport = NamedOrders(ORDERS)
    with play(fixture, allowance, transport, UNSEEN_ATTACK_DICE) as session:
        session.say("Explorer 0 attacks the creature; Explorer 1 holds.")
        packet = next(c for c in transport.contexts if c["request"]["operation"] == "HUMAN")
        assert mentions(packet, "wild-1", "Creature 1") == []
        lighting = packet["lighting"]
        assert lighting["ambient"] == "DARKNESS"
        assert [(s["source_id"], s["emission"], s["radius_ft"], s["own_side"]) for s in lighting["light_sources_known_to_your_side"]] \
            == [("s1", "MAGICAL", 15, True)]
        assert any("only attack an opponent it currently sees" in rule for rule in lighting["constraints"])
        rows = {r["actor_id"]: r["lighting"] for r in packet["actors"]}
        assert rows["exp-0"]["own_vision"]["standing_in_light"] is True
        assert rows["exp-1"]["own_vision"]["standing_in_light"] is False
        assert rows["exp-1"]["hands"] == {"available": 2, "taken_by_equipment": 1, "taken_by_carried_lights": 0, "free": 1}
        assert all(r["light_actions_orderable_in_round_plan"] is False for r in rows.values())
        option_targets = {t for row in packet["actors"] for o in row.get("options", ()) for t in o.get("currently_legal_targets", ())}
        assert "wild-1" not in option_targets and "wild-0" in option_targets


def test_the_foes_packet_carries_the_foes_own_vision_and_the_party_light_only_because_its_bearer_is_seen():
    fixture, allowance = attacked_in_the_dark()
    transport = NamedOrders(ORDERS)
    with play(fixture, allowance, transport, UNSEEN_ATTACK_DICE) as session:
        session.say("Explorer 0 attacks the creature; Explorer 1 holds.")
        packet = next(c for c in transport.contexts if c["request"]["operation"] == "INDEPENDENT")
        rows = {r["actor_id"]: r["lighting"]["own_vision"] for r in packet["actors"]}
        assert rows["wild-0"] == {"profile": "GOBLIN", "infravision_ft": 60, "standing_in_light": True, "infravision_usable_now": False}
        assert rows["wild-1"]["infravision_usable_now"] is True, "standing in the dark, it can use its infravision"
        shown = packet["lighting"]["light_sources_known_to_your_side"]
        assert [(s["source_id"], s["own_side"]) for s in shown] == [("s1", False)], "seen on Explorer 0, not the foes' own"


def test_a_light_lying_where_only_the_party_knows_of_it_is_in_the_partys_packet_and_not_the_foes():
    fixture, allowance = lit_fixture(LIT_AND_UNLIT, sources=(torch("g1", position=(30.0, 30.0, 0.0)),), human=("exp-0",))
    transport = NamedOrders({"exp-0": None, "exp-1": None, "wild-0": None, "wild-1": None})
    with play(fixture, allowance, transport, (*PARTY_FIRST, *([MISS] * 40))) as session:
        session.say("Hold.")
        by_operation = {c["request"]["operation"]: c["lighting"]["light_sources_known_to_your_side"] for c in transport.contexts}
        assert [s["source_id"] for s in by_operation["HUMAN"]] == ["g1"]
        assert by_operation["INDEPENDENT"] == []


# ── Which light sources are projected to the party ───────────────────────────

def test_a_light_on_the_ground_that_the_party_does_not_know_of_is_not_projected_but_authority_keeps_it():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (0.0, 12.0), "wild-0": (45.0, 0.0)},
                  sources=(torch("g1", position=(50.0, 5.0, 0.0), known=False),))
    assert party_sees(engine) == ["wild-0"], "the foe is lit, so it is seen"
    assert engine.lighting_state(scope="player")["sources"] == []
    assert engine.geoviewer_scene()["illumination"]["sources"] == []
    assert [s["source_id"] for s in engine.lighting_state(scope="authority")["sources"]] == ["g1"]


def test_a_foe_borne_light_is_projected_only_while_its_bearer_is_seen():
    behind = room({"exp-0": (0.0, 0.0), "exp-1": (-8.0, 0.0), "wild-0": (10.0, 0.0), "wild-1": (16.0, 0.0)},
                  sources=(torch("ft", holder="wild-1", known=False),))
    assert party_sees(behind) == ["wild-0"], "the bearer is lit by its own torch but hidden behind the first foe"
    assert behind.sight_of("exp-0", "wild-1").reason == "NO_LINE_OF_SIGHT"
    assert behind.lighting_state(scope="player")["sources"] == []
    assert mentions(behind.geoviewer_scene(), "wild-1", "Creature 1") == []
    open_ground = room({"exp-0": (0.0, 0.0), "exp-1": (-8.0, 12.0), "wild-0": (10.0, 20.0), "wild-1": (16.0, 0.0)},
                       sources=(torch("ft", holder="wild-1", known=False),))
    assert party_sees(open_ground) == ["wild-0", "wild-1"]
    row, = open_ground.lighting_state(scope="player")["sources"]
    assert (row["source_id"], row["bearer_id"], row["own_side"], row["remaining_seconds"]) == ("ft", "wild-1", False, None), \
        "the party learns where it burns, never how long the foe's torch has left"


def test_the_burn_time_of_a_light_is_projected_only_for_lights_the_party_carries():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (10.0, 20.0)},
                  sources=(torch("mine", holder="exp-1", remaining=900), torch("theirs", holder="wild-0", known=False, remaining=450)))
    rows = {r["source_id"]: r for r in engine.lighting_state(scope="player")["sources"]}
    assert rows["mine"]["remaining_seconds"] == 900 and rows["theirs"]["remaining_seconds"] is None
    assert {r["source_id"]: r["remaining_seconds"] for r in engine.lighting_state(scope="authority")["sources"]} \
        == {"mine": 900, "theirs": 450}


# ── The scene and the engine never disagree ──────────────────────────────────

def test_the_scene_illumination_is_exactly_the_engines_player_projection():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)},
                  sources=(torch("t1", holder="exp-1"), light_spell("s1", position=(20.0, 20.0, 0.0))))
    scene = engine.geoviewer_scene()["illumination"]
    state = engine.lighting_state(scope="player")
    assert scene["status"] == "AVAILABLE" and scene["ambient"] == state["ambient"]
    assert scene["ledger_version"] == state["ledger_version"] and scene["clock_seconds"] == state["clock_seconds"]
    projected = [(r["source_id"], r["label"], r["emission"], r["radius_ft"], r["point_ft"], r["bearer_id"], r["grounded"],
                  r["own_side"], r["remaining_seconds"]) for r in state["sources"]]
    drawn = [(r["source_id"], r["label"], r["emission"], r["radius_ft"], [r["position"]["x_ft"], r["position"]["y_ft"], r["position"]["z_ft"]],
              r["bearer_id"], r["grounded"], r["own_side"], r["remaining_seconds"]) for r in scene["sources"]]
    assert drawn == projected and len(drawn) == 2
    GeoViewerView.model_validate(engine.geoviewer_scene())


def test_each_attackers_relation_to_a_foe_follows_that_attackers_own_sight():
    engine = room({"exp-0": (50.0, 5.0), "exp-1": (45.0, 0.0), "wild-0": (50.0, 0.0)}, vision={"exp-0": "HUMAN", "exp-1": "DWARF"})
    rows = {row["actor_id"]: {t["actor_id"]: t for t in row["targets"]} for row in engine.geoviewer_scene()["relations"]}
    human, dwarf = rows["exp-0"]["wild-0"], rows["exp-1"]["wild-0"]
    assert human["state"] == "NOT_SEEN" and "sight" not in human, "in reach and in the clear, yet not seen by this combatant"
    assert dwarf["state"] == "MELEE_IN_REACH" and dwarf["sight"] == "INFRAVISION"
    assert {t["state"] for t in rows["wild-0"].values()} == {"NOT_DISCLOSED"}, "the foe's own sight is never disclosed"
    GeoViewerView.model_validate(engine.geoviewer_scene())


def test_the_scene_follows_the_authoritative_state_when_a_light_goes_out_or_day_breaks():
    engine = room({"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, sources=(torch("t1", holder="exp-1"),))
    first = engine.geoviewer_scene()
    assert [c["actor_id"] for c in first["combatants"] if c["actor_id"].startswith("wild")] == ["wild-0"]
    assert engine.light_command(command(CommandKind.EXTINGUISH, "out", "exp-1", "t1")).accepted
    dark = engine.geoviewer_scene()
    assert [c["actor_id"] for c in dark["combatants"] if c["actor_id"].startswith("wild")] == []
    assert dark["illumination"]["sources"] == [] and dark["state_version"] > first["state_version"]
    assert mentions(dark, "wild-0", "Creature 0") == []
    assert engine.set_ambient_light("DAYLIGHT")
    day = engine.geoviewer_scene()
    assert day["illumination"]["ambient"] == "DAYLIGHT" and day["state_version"] > dark["state_version"]
    assert [c["actor_id"] for c in day["combatants"] if c["actor_id"].startswith("wild")] == ["wild-0", "wild-1"]


# ── Queries never change the encounter ───────────────────────────────────────

def test_reading_every_lighting_view_changes_nothing():
    engine = room({"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)},
                  sources=(torch("t1", holder="exp-1"), torch("g1", position=(1.0, 0.0, 0.0), known=False)))
    before = (engine.version, len(engine.journal()), authority(engine), engine.snapshot())
    for _ in range(3):
        engine.lighting_state(scope="player")
        engine.lighting_state(scope="authority")
        engine.geoviewer_scene()
        engine.player_view()
        engine.player_query_actors()
        engine.sight_of("exp-0", "wild-0")
        engine.lighting_context(("exp-0", "exp-1"), human=True)
        engine.lighting_actor_context("exp-1")
        engine.lighting_environment_facts()
        engine.player_can_see("wild-0")
    assert (engine.version, len(engine.journal()), authority(engine), engine.snapshot()) == before


def test_previewing_a_light_command_for_the_model_never_executes_it():
    engine = room({"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, sources=(torch("t1", holder="exp-1"),))
    context = engine.lighting_actor_context("exp-1")
    assert {a["command"] for a in context["legal_light_actions"]} >= {"EXTINGUISH", "DROP"}
    assert authority(engine)["sources"][0]["state"] == "LIT" and authority(engine)["actions_used"] in ([], {}, ())


def test_the_collective_planner_counts_contact_only_where_the_attacker_can_see_the_opponent():
    """The dwarf and the human both stand against a foe that only the dwarf can see; the pair list says so."""
    from aidm.combat.collective import collective_context
    engine = room({"exp-0": (50.0, 5.0), "exp-1": (45.0, 0.0), "wild-0": (50.0, 0.0)}, vision={"exp-0": "HUMAN", "exp-1": "DWARF"})
    names = {a.encounter_actor_id: a.display_name for a in engine.definition.members if a.encounter_actor_id != "wild-1"}
    pairs = collective_context(engine, ["exp-0", "exp-1"], {"target_names": names}, {})["collective_tactics"]["contact_pairs"]
    assert ["exp-1", "wild-0"] in pairs and ["exp-0", "wild-0"] not in pairs


# ── Refused at construction, never guessed ───────────────────────────────────

def test_a_scene_without_light_facts_for_every_combatant_is_refused_by_the_fixture_and_again_by_the_engine():
    """Two independent guards: the fixture registry refuses it, and an engine built past the registry still refuses."""
    from aidm.battle_registry import NotPlayable
    from aidm.illumination.runtime import IlluminationRuntime, LightingError
    fixture, allowance = lit_fixture({**LIT_AND_UNLIT}, sources=(torch("t1", holder="exp-1"),), human=())
    scene = fixture.lighting.scene
    incomplete = replace(scene, actors=scene.actors[:-1])
    with pytest.raises(NotPlayable, match="Valid reviewed lighting scene"):
        replace(fixture, lighting=replace(fixture.lighting, scene=incomplete))
    sides = {m.encounter_actor_id: m.side_id for m in fixture.definition.members}
    with pytest.raises(LightingError, match="Light facts are missing for encounter actors: wild-1"):
        IlluminationRuntime(incomplete, fixture.lighting.reference, now=0, actor_sides=sides, party_side="expedition")


def test_a_light_held_by_nobody_in_the_encounter_is_refused():
    fixture, allowance = lit_fixture({**LIT_AND_UNLIT}, sources=(torch("t1", holder="stranger"),), human=())
    with pytest.raises(CombatError, match="Invalid lighting setup"):
        lit_engine(fixture, allowance)


def test_an_unknown_vision_profile_is_refused_rather_than_defaulted():
    fixture, allowance = lit_fixture({**LIT_AND_UNLIT}, sources=(torch("t1", holder="exp-1"),), human=(), vision={"exp-0": "NOT_A_PROFILE"})
    with pytest.raises(CombatError, match="Invalid lighting setup"):
        lit_engine(fixture, allowance)


def test_a_light_outside_the_authored_bounds_is_refused():
    fixture, allowance = lit_fixture({**LIT_AND_UNLIT}, sources=(torch("t1", position=(500.0, 0.0, 0.0)),), human=())
    with pytest.raises(CombatError, match="outside the authored bounds"):
        lit_engine(fixture, allowance)


def test_observers_and_targets_the_engine_does_not_know_fail_closed_to_not_seen():
    engine = room({"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, sources=(torch("t1", holder="exp-1"),))
    assert not engine.sight_of("stranger", "wild-0") or engine.sight_of("stranger", "wild-0").visible is not True
    assert not engine.sight_of("exp-0", "stranger") or engine.sight_of("exp-0", "stranger").visible is not True
    assert sees(engine, "exp-0", "wild-0") is True
