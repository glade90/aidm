"""AIDM-DES-018.2.3 — the reviewed lighting every playable battle gets, built from its own roster and equipment.

Purpose: Prove "lighting is wired into all the battles" without a database: each battle that has positions gets a
         reviewed starting light state (who carries the lantern or torch, how each combatant sees, ambient light) chosen
         by the same hands rule the engine applies; the Bookkeeper admits it; and everything that cannot be modelled
         honestly (no positions, unknown vision, no free hand) leaves the battle exactly as it was, with the reason.
         The startup step reads the SQL reference read-only and fails closed; nothing here runs the migration.
Usage:   python -m pytest aidm/illumination/test/test_scenes.py -q
Notes:   The S25-shaped battle is the offline reviewed-movement fixture (three fighters against six goblins, Alho with
         a flail and no shield). The five reviewed stock battles are the same offline admissions the movement tests use.
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
"""
from __future__ import annotations

import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pytest

from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import equipment_hands
from aidm.combat.rules_reference import UnsupportedRule
from aidm.combat.state import EquipmentRef
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy
from aidm.illumination import scenes
from aidm.illumination.lab import lighting_lab_fixtures
from aidm.illumination.ledger import LightState
from aidm.illumination.reference import migration_seed_reference
from aidm.illumination.runtime import LightingScene
from aidm.illumination.scenes import (PARTY_FLASKS, PARTY_LANTERN_SECONDS, REVIEWED_WEAPON_HANDS, attach_lighting,
                                      attach_reviewed_lighting, plan_lighting)
from aidm.illumination.test.lighting_support import equip, lit_engine
from aidm.illumination.test.test_illumination_reference import fake_reader
from aidm.test.test_all_b1_movement import OrdinaryModifierDouble, approved, inputs
from aidm.test.test_movement_occupancy import offline_reviewed_battle

REPO = Path(__file__).resolve().parents[3]
REFERENCE = migration_seed_reference()
S25_FOES = tuple(f"b1-s25-goblin-0{n}" for n in range(1, 7))


@lru_cache(maxsize=1)
def s25_shaped():
    return offline_reviewed_battle(protected=True, uat=True, missile=True)


def service_for(*fixtures, **options):
    return CombatSessionService(
        **{"whole_party": True, "party_plan_agent": Transport([]).agent(), "intent_policy": NarrationPolicy(),
           "roll_source_factory": lambda: FixedRollSource((6, 3, 1)), "battle_fixtures": tuple(fixtures),
           "require_authoritative_rules": True, "fixture_modifier_policy": OrdinaryModifierDouble(), **options})


def start(fixture):
    """The engine of a fresh encounter on this battle, built by the real session service (real admission rules)."""
    return service_for(fixture)._fresh_encounter("scene-test", fixture.fixture_id).engine


def with_foe_species(fixture, species):
    """A stand-in of the battle whose foes are `species`; plan_lighting only reads these attributes."""
    ref = f"Rules.Monster:MentzerBECMI:{species}:2026-11-22"
    definition = fixture.definition
    force = definition.opposing_forces[0]
    foes = tuple(replace(a, source_ref=ref, tactical_source_ref=ref) for a in force.side.members)
    force = replace(force, side=replace(force.side, members=foes),
                    groups=tuple(replace(g, monster_definition_ref=ref) for g in force.groups))
    return stand_in(fixture, definition=replace(definition, opposing_forces=(force,)))


def stand_in(fixture, **changes):
    fields = ("fixture_id", "definition", "profile", "rules_snapshot", "hit_chart", "melee_plan", "lighting",
              "initial_game_seconds")
    return SimpleNamespace(**{**{name: getattr(fixture, name) for name in fields}, **changes})


# ── The S25-shaped battle ────────────────────────────────────────────────────

def test_the_lantern_goes_to_the_one_fighter_with_a_free_hand_and_everything_else_is_reviewed_data():
    plan = plan_lighting(s25_shaped(), REFERENCE)
    assert plan.attached and plan.fixture_id == "reviewed-movement-v1"
    scene = plan.scene
    assert (scene.scene_ref, scene.ambient, scene.provenance) == ("reviewed-movement-v1:lighting:v1", "DARKNESS",
                                                                 "REVIEWED_FIXTURE")
    (lantern,) = scene.sources
    assert (lantern.source_id, lantern.profile_code, lantern.state, lantern.remaining_seconds, lantern.holder_id) == (
        "alho-lantern", "LANTERN", LightState.LIT, PARTY_LANTERN_SECONDS, "alho")
    assert lantern.known_to_sides == frozenset({"party-3v3"}), "the party knows its own lantern"
    assert scene.fuel_flasks == (("alho", PARTY_FLASKS),) and PARTY_LANTERN_SECONDS == 7200 and PARTY_FLASKS == 1
    assert {a.actor_id: a.vision_profile for a in scene.actors} == {
        "alho": "HUMAN", "evro": "HUMAN", "sho-rembo": "HALFLING", **{g: "GOBLIN" for g in S25_FOES}}
    assert {a.hands_available for a in scene.actors} == {2}
    assert scene.weapon_hands_assumed == REVIEWED_WEAPON_HANDS == (("flail", 1),)
    text = " | ".join(plan.notes)
    assert "Alho carries a lit lantern" in text and "HOUSE_ASSUMPTION" in text and "flail" in text
    assert "every foe here sees in the dark" in text, "goblins have infravision, so they need no light"


def test_the_battle_starts_in_the_real_session_with_goblins_one_and_two_seen_and_four_in_the_dark():
    lit = attach_lighting((s25_shaped(),), REFERENCE).fixtures[0]
    assert lit.lighting is not None and s25_shaped().lighting is None, "attaching never changes the original"
    engine = start(lit)
    assert engine.lighting_enabled and engine.bookkeeper.mode.value == "COMBAT"
    state = engine.lighting_state(scope="authority")
    (lantern,) = state["sources"]
    assert (lantern["bearer_id"], lantern["state"], lantern["radius_ft"], lantern["remaining_seconds"]) == (
        "alho", "LIT", 30, 7200)
    assert lantern["expires_at"] == state["clock_seconds"] + 7200, "expiry follows the GameClock"
    seen = {t for t in S25_FOES if engine.player_can_see(t)}
    assert seen == set(S25_FOES[:2]), "25 ft and 26.9 ft are inside the lantern; 37 ft and beyond are not"
    assert state["ambient"] == "DARKNESS" and state["scene_provenance"] == "REVIEWED_FIXTURE"
    assert engine.lighting_environment_facts() == (("FULL_DAYLIGHT", False),), "a lantern never makes daylight"


def test_alho_handles_the_lantern_by_the_hands_rule_and_the_others_cannot():
    engine = start(attach_lighting((s25_shaped(),), REFERENCE).fixtures[0])
    ctx = {i: engine.lighting_actor_context(i) for i in ("alho", "evro", "sho-rembo")}
    assert ctx["alho"]["hands"] == {"available": 2, "taken_by_equipment": 1, "taken_by_carried_lights": 1, "free": 0}
    assert [c["source_id"] for c in ctx["alho"]["carried_lights"]] == ["alho-lantern"]
    assert ctx["evro"]["hands"]["free"] == ctx["sho-rembo"]["hands"]["free"] == 0, "a shield and a weapon fill two hands"
    assert {row["command"] for row in ctx["alho"]["legal_light_actions"]} == {"EXTINGUISH", "DROP"}
    assert ctx["evro"]["legal_light_actions"] == [] and ctx["sho-rembo"]["legal_light_actions"] == []


def test_the_bearer_is_chosen_by_free_hands_not_by_roster_order():
    fixture = s25_shaped()
    party = fixture.definition.party
    reordered = tuple(sorted(party.members, key=lambda a: a.encounter_actor_id != "alho"))[::-1]
    assert [a.encounter_actor_id for a in reordered][-1] == "alho", "Alho is now LAST in the roster"
    odd = stand_in(fixture, definition=replace(fixture.definition, party=replace(party, side=replace(party.side, members=reordered))))
    plan = plan_lighting(odd, REFERENCE)
    assert plan.attached and [s.holder_id for s in plan.scene.sources] == ["alho"], plan.notes
    assert plan.scene.fuel_flasks == (("alho", 1),), "the spare flask goes with the lantern"


def test_without_the_reviewed_flail_assumption_nobody_in_this_party_can_carry_a_light(monkeypatch):
    monkeypatch.setattr(scenes, "REVIEWED_WEAPON_HANDS", ())
    plan = plan_lighting(s25_shaped(), REFERENCE)
    assert not plan.attached and plan.scene is None
    assert plan.notes == ("no party member has a free hand for a light beside weapon and shield; left unlit",)
    fixture = s25_shaped()
    flail = next(a for a in fixture.definition.party.members if a.encounter_actor_id == "alho")
    provider = scenes._provider(fixture)
    assert equipment_hands(provider, fixture.profile, flail, "flail") is None, "the rules reference gives no hands"
    assert equipment_hands(provider, fixture.profile, flail, "flail", {"flail": 1}) == 1


def test_a_flail_and_a_lantern_may_attack_but_a_flail_a_shield_and_a_lantern_need_three_hands():
    lab5 = next(f for f in lighting_lab_fixtures() if f.fixture_id == "lighting-lab-s25-lantern-and-movement")
    engine, _ = lit_engine(lab5, None)
    intent = engine.preflight_attack("alho", "ATTACK_MELEE", "flail", provenance="EXPLICIT")
    assert (intent.action, intent.weapon_ref) == ("ATTACK_MELEE", "flail"), "one hand for the flail, one for the lantern"
    shield = EquipmentRef("ordinary-shield", "Ordinary shield", "test.review")
    engine, _ = lit_engine(equip(lab5, "alho", shield), None)
    with pytest.raises(UnsupportedRule) as caught:
        engine.preflight_attack("alho", "ATTACK_MELEE", "flail", provenance="EXPLICIT")
    assert str(caught.value).startswith("Hand occupancy: the attack needs 1 hand(s), an equipped shield 1 and carried light(s) 1")


def test_an_assumed_hands_value_never_overrides_one_the_rules_reference_established():
    fixture = s25_shaped()
    evro = next(a for a in fixture.definition.party.members if a.encounter_actor_id == "evro")
    provider = scenes._provider(fixture)
    assert equipment_hands(provider, fixture.profile, evro, "longsword") == 2, "one hand and a shield"
    assert equipment_hands(provider, fixture.profile, evro, "longsword", {"longsword": 2}) == 2
    assert equipment_hands(provider, fixture.profile, evro, "no-such-weapon", {"no-such-weapon": 1}) is None, "unknown weapon"
    with pytest.raises(ValueError):
        LightingScene("x", weapon_hands_assumed=(("flail", 3),))
    with pytest.raises(ValueError):
        LightingScene("x", weapon_hands_assumed=(("flail", 1), ("flail", 2)))


# ── Fail closed: what cannot be modelled honestly is left exactly as it was ───

def test_a_battle_without_computed_geometry_is_left_exactly_as_it_was_and_says_why():
    from aidm.combat.test.test_generic_targeting import fixture as stationary
    plain = stationary()
    plan = plan_lighting(plain, REFERENCE)
    assert not plan.attached and "no computed geometry" in plan.notes[0] and "plays exactly as before" in plan.notes[0]
    done = attach_lighting((plain,), REFERENCE)
    assert done.fixtures[0] is plain, "the very same object comes back"
    assert done.lines == (f"LIGHTING {plain.fixture_id} not attached: {plan.notes[0]}",)


@pytest.mark.parametrize("species", ["OGRE", "", "GOBLIN:EXTRA"])
def test_a_foe_kind_with_no_reviewed_vision_leaves_the_whole_battle_unlit(species):
    plan = plan_lighting(with_foe_species(s25_shaped(), species), REFERENCE)
    assert not plan.attached
    assert "no reviewed vision profile for b1-s25-goblin-01" in plan.notes[0] and plan.notes[0].endswith("left unlit")


def test_a_party_race_with_no_reviewed_vision_leaves_the_whole_battle_unlit():
    fixture = s25_shaped()
    party = tuple(replace(a, class_level_ref="gnome.1" if a.encounter_actor_id == "evro" else a.class_level_ref)
                  for a in fixture.definition.party.members)
    odd = stand_in(fixture, definition=replace(fixture.definition,
                                               party=replace(fixture.definition.party,
                                                             side=replace(fixture.definition.party.side, members=party))))
    plan = plan_lighting(odd, REFERENCE)
    assert not plan.attached and "no reviewed vision profile for evro (class-level reference)" in plan.notes[0]


def test_a_battle_that_already_has_a_reviewed_scene_is_never_replaced():
    lab = lighting_lab_fixtures()[0]
    plan = plan_lighting(lab, REFERENCE)
    assert (plan.attached, plan.notes) == (False, ("already has a reviewed lighting scene",))
    assert attach_lighting((lab,), REFERENCE).fixtures[0] is lab


# ── Foes that need light, and daylight ───────────────────────────────────────

def test_a_foe_kind_that_cannot_see_in_the_dark_carries_a_torch_the_party_does_not_know_about():
    plan = plan_lighting(with_foe_species(s25_shaped(), "BANDIT"), REFERENCE)
    assert plan.attached, plan.notes
    ours, theirs = plan.scene.sources
    assert (ours.source_id, ours.holder_id) == ("alho-lantern", "alho")
    assert (theirs.source_id, theirs.profile_code, theirs.state, theirs.remaining_seconds) == (
        "b1-s25-goblin-01-torch", "TORCH", LightState.LIT, None)
    assert theirs.holder_id == "b1-s25-goblin-01" and theirs.known_to_sides == frozenset(), "unknown until it is seen"
    assert {a.vision_profile for a in plan.scene.actors if a.actor_id in S25_FOES} == {"HUMAN"}
    assert "carries a lit torch (its kind cannot see in the dark)" in " | ".join(plan.notes)


def test_a_foe_that_needs_light_but_has_no_free_hand_fights_in_the_partys_light():
    from aidm.combat.state import EquipmentRef
    fixture = with_foe_species(s25_shaped(), "BANDIT")
    shield = EquipmentRef("ordinary-shield", "Ordinary shield", "test.review")
    force = fixture.definition.opposing_forces[0]
    foes = tuple(replace(a, equipped_items=(*a.equipped_items, shield)) for a in force.side.members)
    shielded = stand_in(fixture, definition=replace(fixture.definition, opposing_forces=(
        replace(force, side=replace(force.side, members=foes)),)))
    plan = plan_lighting(shielded, REFERENCE)
    assert plan.attached and [s.source_id for s in plan.scene.sources] == ["alho-lantern"]
    assert "no foe that needs light has a free hand for a torch" in " | ".join(plan.notes)


def test_reviewed_daylight_means_daylight_and_nobody_carries_a_light():
    fixture = s25_shaped()
    day = stand_in(fixture, melee_plan=SimpleNamespace(facts=(("FULL_DAYLIGHT", True), ("OPEN_GROUND", True))))
    plan = plan_lighting(day, REFERENCE)
    assert plan.attached and plan.scene.ambient == "DAYLIGHT" and plan.scene.sources == () and plan.scene.fuel_flasks == ()
    assert "DAYLIGHT (reviewed fact FULL_DAYLIGHT)" in plan.notes[0]
    night = stand_in(fixture, melee_plan=SimpleNamespace(facts=(("FULL_DAYLIGHT", False),)))
    assert plan_lighting(night, REFERENCE).scene.ambient == "DARKNESS"
    for facts in ((), (("FULL_DAYLIGHT", "yes"),), (("FULL_DAYLIGHT", 1),)):
        odd = stand_in(fixture, melee_plan=SimpleNamespace(facts=facts))
        assert plan_lighting(odd, REFERENCE).scene.ambient == "DARKNESS", facts


# ── All the battles ──────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def playable_battles():
    from aidm.b1_live import prepare_reviewed_battles
    from aidm.movement_live import prepare_playable_fixtures
    query, _, config = inputs()
    cfg = approved(config)
    _, results = prepare_reviewed_battles(query, cfg)
    return prepare_playable_fixtures(query, cfg, tuple(r.fixture for r in results))


def test_all_five_reviewed_stock_battles_and_the_reference_battle_get_light_and_still_start():
    battles = playable_battles()
    assert [f.fixture_id for f in battles] == ["b1.stock.12", "b1.stock.15", "b1.stock.16", "b1.stock.20", "b1.stock.25",
                                               "reviewed-movement-v1"]
    done = attach_lighting(battles, REFERENCE)
    assert all(p.attached for p in done.plans), [p.notes for p in done.plans]
    for before, lit in zip(battles, done.fixtures):
        assert type(lit) is type(before) and lit.lighting is not None and before.lighting is None
        assert (lit.source_id if hasattr(lit, "source_id") else None) == (before.source_id if hasattr(before, "source_id") else None)
        assert lit.rules_snapshot is before.rules_snapshot and lit.movement_snapshot is before.movement_snapshot
        assert lit.definition == before.definition, "lighting never edits the roster, equipment or positions"
        scene = lit.lighting.scene
        assert scene.ambient == "DARKNESS" and scene.provenance == "REVIEWED_FIXTURE"
        assert [s.profile_code for s in scene.sources if s.holder_id == "alho"] == ["LANTERN"]
    kinds = {f.fixture_id: {a.vision_profile for a in f.lighting.scene.actors if a.actor_id not in ("alho", "evro", "sho-rembo")}
             for f in done.fixtures}
    assert kinds == {"b1.stock.12": {"NONHUMAN_MONSTER"}, "b1.stock.15": {"NONHUMAN_MONSTER"}, "b1.stock.16": {"GOBLIN"},
                     "b1.stock.20": {"HUMAN"}, "b1.stock.25": {"GOBLIN"}, "reviewed-movement-v1": {"GOBLIN"}}
    torches = {f.fixture_id: [s.source_id for s in f.lighting.scene.sources if s.profile_code == "TORCH"]
               for f in done.fixtures}
    assert {k: len(v) for k, v in torches.items()} == {"b1.stock.12": 0, "b1.stock.15": 0, "b1.stock.16": 0,
                                                      "b1.stock.20": 1, "b1.stock.25": 0, "reviewed-movement-v1": 0}, \
        "only the bandits (human, no infravision) carry a light of their own"
    svc = service_for(*done.fixtures)
    for fixture in done.fixtures:
        engine = svc._fresh_encounter(f"all-{fixture.fixture_id}", fixture.fixture_id).engine
        assert engine.lighting_enabled and engine.lighting_state(scope="authority")["scene_ref"].startswith(fixture.fixture_id)
        assert {c.encounter_actor_id for c in engine.definition.members} == {a.actor_id for a in fixture.lighting.scene.actors}


def test_the_unlit_originals_are_untouched_so_dropping_the_attachment_restores_todays_behaviour():
    battles = playable_battles()
    assert all(f.lighting is None for f in battles)
    svc = service_for(*battles)
    engine = svc._fresh_encounter("plain", battles[4].fixture_id).engine
    assert engine.lighting_enabled is False and engine.lighting_state() is None and engine.bookkeeper is None


def test_the_referee_panel_works_over_the_real_s25_battle_when_the_host_opts_in():
    from fastapi.testclient import TestClient
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.combat.test.test_party_plan import start as start_in_browser
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    lit = attach_lighting((s25_shaped(),), REFERENCE).fixtures[0]
    svc = service_for(lit, lighting_lab=True)
    assert svc.has_lighting_lab, "the host opted in and a battle models lighting"
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test", "AIDM_LIGHTING_LAB": "1"}),
                          logger=FakeLogger(), combat_session_handler=svc)
    with TestClient(app) as client:
        start_in_browser(client, lit)
        assert 'id="lighting-lab"' in client.get("/chat").text
        lab = client.get("/api/lighting-lab/state", params={"session_id": "s1"}).json()["lab"]
        assert lab["scenario"] is None, "a reviewed battle has no lab scenario text; the panel shows its real state"
        assert [(x["source_id"], x["state"], x["remaining_seconds"]) for x in lab["sources"]] == [("alho-lantern", "LIT", 7200)]
        assert lab["audit"]["hidden_foes"] == list(S25_FOES[2:]) and lab["audit"]["clean"]
        reply = client.post("/api/lighting-lab/command", json={"session_id": "s1", "preview": False, "op": {
            "op": "LIGHT", "kind": "EXTINGUISH", "actor_id": "alho", "source_id": "alho-lantern"}})
        assert reply.status_code == 200, reply.text
        body = reply.json()
        assert (body["result"]["accepted"], body["result"]["code"]) == (True, "OK")
        assert body["lab"]["audit"]["hidden_foes"] == list(S25_FOES), "no light, no sight of any goblin"
        assert body["lab"]["audit"]["clean"] is True


# ── The startup step: read-only, fail closed ─────────────────────────────────

def test_the_startup_step_attaches_light_from_the_sql_reference_using_only_the_four_reviewed_selects():
    from aidm import catalogue
    reader = fake_reader()
    fixtures, lines = attach_reviewed_lighting(reader, (s25_shaped(),))
    assert fixtures[0].lighting is not None and fixtures[0].lighting.reference.origin == "SQL_READBACK"
    assert lines[0].startswith("LIGHTING ACTIVE (") and "attached to 1 of 1 battles" in lines[0]
    assert lines[1].startswith("LIGHTING reviewed-movement-v1 attached:")
    assert {sql for sql, _ in reader.calls} == {catalogue.LIGHT_GEAR_SQL, catalogue.LIGHT_SOURCE_SQL,
                                                 catalogue.LIGHT_VISION_SQL, catalogue.LIGHT_PARAMETER_SQL}
    assert all(sql.lstrip().upper().startswith("SELECT") for sql, _ in reader.calls)


@pytest.mark.parametrize("reader", [
    lambda sql, params: (_ for _ in ()).throw(RuntimeError("Invalid object name 'Rules.LightSourceDefinition'")),
    lambda sql, params: [],
    lambda sql, params: [{"unexpected": 1}],
], ids=["table missing", "rows missing", "rows malformed"])
def test_when_the_reference_is_not_active_every_battle_is_returned_unchanged_with_one_clear_line(reader):
    battles = (s25_shaped(),)
    fixtures, lines = attach_reviewed_lighting(reader, battles)
    assert fixtures == battles and fixtures[0] is battles[0] and fixtures[0].lighting is None
    assert len(lines) == 1 and lines[0].startswith("LIGHTING NOT ACTIVE: the reviewed reference could not be read (")
    assert "battles play without light" in lines[0] and "after owner approval" in lines[0]
    assert "Rules." not in lines[0], "the console line never carries SQL object names or driver text"


def test_the_trial_admission_refuses_a_scene_the_bookkeeper_would_refuse(monkeypatch):
    fixture = s25_shaped()
    plan = plan_lighting(fixture, REFERENCE)
    bad = replace(plan.scene, sources=(replace(plan.scene.sources[0], holder_id="nobody"),))
    problem = scenes._refused_by_bookkeeper(fixture, bad, REFERENCE, scenes._provider(fixture))
    assert problem is not None and "not an encounter actor" in problem
    monkeypatch.setattr(scenes, "_refused_by_bookkeeper", lambda *a: "forced")
    refused = plan_lighting(fixture, REFERENCE)
    assert not refused.attached and refused.notes == ("the Bookkeeper refused the scene (forced); left unlit",)


def test_a_battle_that_refuses_the_attached_scene_is_reported_and_stays_unlit(monkeypatch):
    fixture = s25_shaped()
    monkeypatch.setattr(scenes, "replace", lambda *a, **k: (_ for _ in ()).throw(ValueError("refused")))
    done = attach_lighting((fixture,), REFERENCE)
    assert done.fixtures[0] is fixture and not done.plans[0].attached
    assert done.plans[0].notes == ("the battle refused the scene (refused); left unlit",)


# ── Guards: the startup path never touches the database beyond reading ───────

def test_nothing_in_the_startup_path_can_run_or_request_the_migration():
    for name in ("aidm/illumination/scenes.py", "aidm/local_runtime.py", "aidm/b1_live.py"):
        source = (REPO / name).read_text(encoding="utf-8")
        assert "migrations" not in source and "LightingReference_20261222" not in source, name
    code = (REPO / "aidm/illumination/scenes.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|EXEC|MERGE|GRANT)\b", code), "no SQL is written here"
    assert "attach_reviewed_lighting" in (REPO / "aidm/local_runtime.py").read_text(encoding="utf-8")
    assert "attach_reviewed_lighting" in (REPO / "aidm/b1_live.py").read_text(encoding="utf-8")


def launcher(monkeypatch, tmp_path, reader):
    """b1_live.main with its SQL-facing pieces replaced by doubles; returns the argv for a two-battle review."""
    from aidm import b1_live, movement_live
    battles = playable_battles()[4:]
    results = [SimpleNamespace(source_id=f.fixture_id, status="READY", blockers=(), fixture=f) for f in battles]
    monkeypatch.setattr(b1_live, "_local_reader", lambda server, driver: (reader, "a" * 40))
    monkeypatch.setattr(b1_live, "reviewed_reference_config", lambda raw: {})
    monkeypatch.setattr(b1_live, "prepare_reviewed_battles", lambda r, config: (None, results))
    monkeypatch.setattr(movement_live, "prepare_playable_fixtures", lambda r, config, fixtures: tuple(fixtures))
    review = tmp_path / "review.json"
    review.write_text("{}", encoding="utf-8")
    return ["--review", str(review)]


def test_the_b1_launcher_reports_active_lighting_in_check_mode_and_serves_the_lit_battles(monkeypatch, tmp_path, capsys):
    import uvicorn
    from aidm import b1_live
    from aidm import config as config_module
    from aidm.web import app as web_app
    argv = launcher(monkeypatch, tmp_path, fake_reader())
    assert b1_live.main(["check", *argv]) == 0
    out = capsys.readouterr().out
    assert "LIGHTING ACTIVE (" in out and "reviewed light attached to 2 of 2 battles" in out
    assert "LIGHTING b1.stock.25 attached:" in out and "LIGHTING reviewed-movement-v1 attached:" in out
    served = {}
    monkeypatch.setattr(config_module, "load_config", lambda **kw: SimpleNamespace(live_llm=True, spell_lab=False))
    monkeypatch.setattr(web_app, "create_chat_app", lambda **kw: served.update(kw) or "app")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.update(ran=app))
    assert b1_live.main(["serve", *argv]) == 0
    assert served["ran"] == "app" and served["require_authoritative_rules"] is True
    assert [f.fixture_id for f in served["battle_fixtures"]] == ["b1.stock.25", "reviewed-movement-v1"]
    assert all(f.lighting is not None for f in served["battle_fixtures"]), "the owner-facing battles carry the light"


def test_the_b1_launcher_says_plainly_when_the_reference_is_not_active_and_serves_the_battles_unlit(monkeypatch, tmp_path, capsys):
    import uvicorn
    from aidm import b1_live
    from aidm import config as config_module
    from aidm.web import app as web_app
    argv = launcher(monkeypatch, tmp_path, lambda sql, params: [])
    assert b1_live.main(["check", *argv]) == 0
    out = capsys.readouterr().out
    assert "LIGHTING NOT ACTIVE: the reviewed reference could not be read" in out and "LIGHTING b1" not in out
    served = {}
    monkeypatch.setattr(config_module, "load_config", lambda **kw: SimpleNamespace(live_llm=True, spell_lab=False))
    monkeypatch.setattr(web_app, "create_chat_app", lambda **kw: served.update(kw) or "app")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    assert b1_live.main(["serve", *argv]) == 0
    assert all(f.lighting is None for f in served["battle_fixtures"]), "exactly today's behaviour until the reference is active"
