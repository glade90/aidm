"""AIDM-DES-018.2.2 — GeoViewer scene facts: authoritative, versioned, player-safe.

Purpose: Prove the server-side contract the browser only draws: roster and roles,
         authoritative positions, relation classification and its documented
         precedence, privacy (nothing hidden or opponent-private), version
         pinning, explicit UNKNOWN handling, arbitrary roster sizes and bounds.
Usage:   python -m pytest aidm/combat/test/test_geoviewer.py -q
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial tests.

The browser never classifies a relation; these tests are the only place the
colour semantics (melee reach, range, line of sight) are decided and checked.
"""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from aidm.battle_registry import BattleFixture, prepare_dice
from aidm.combat import geoviewer as gv
from aidm.combat.fixtures import canonical_computed_scene, canonical_three_vs_three
from aidm.combat.missile_fixtures import missile_test_battle
from aidm.combat.pequod_rules import _actor_class
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile, UnsupportedRule, class_level_parts
from aidm.combat.session import CombatSessionService
from aidm.combat.state import MeleeEligibility
from aidm.combat.test.test_combat_session import FakeLogger, act, make_app, start
from aidm.combat.test.test_engine import make_engine
from aidm.combat.test.test_missile import make as make_missile_engine
from aidm.combat_reference_repository import ClassLevelKey
from aidm.config import load_config
from aidm.geometry import SpatialError, SpatialErrorCode
from aidm.meta.geoviewer_view import GeoViewerView
from aidm.web.app import create_chat_app

RANGES = (50.0, 100.0, 150.0)


# ── Pure classification: one documented precedence table ────────────────────────
@pytest.mark.parametrize("mode,distance,los,reach,ranges,expected", [
    # 1. No established weapon.
    (None, 5, True, True, None, gv.UNKNOWN_WEAPON),
    ("wand", 5, True, True, None, gv.UNKNOWN_WEAPON),
    # 2. Melee weapon: reach decides, LOS only colours a confirmed reach.
    ("melee", 5, True, True, None, gv.MELEE_IN_REACH),
    ("melee", 5, False, True, None, gv.MELEE_BLOCKED),
    ("melee", 5, None, True, None, gv.UNKNOWN_LOS),
    ("melee", 20, True, False, None, gv.OUT_OF_RANGE),
    ("melee", 20, None, False, None, gv.OUT_OF_RANGE),
    ("melee", None, True, None, None, gv.UNKNOWN_RANGE),
    ("melee", 5, True, None, None, gv.UNKNOWN_RANGE),
    # 3. Missile weapon: range band (outermost) and LOS.
    ("missile", 10, True, False, RANGES, gv.MISSILE_CLEAR),
    ("missile", 150, True, False, RANGES, gv.MISSILE_CLEAR),          # boundary is in range
    ("missile", 150.01, True, False, RANGES, gv.OUT_OF_RANGE),
    ("missile", 60, False, False, RANGES, gv.MISSILE_BLOCKED),
    ("missile", 60, None, False, RANGES, gv.UNKNOWN_LOS),
    ("missile", None, True, None, RANGES, gv.UNKNOWN_RANGE),
    ("missile", 60, True, None, None, gv.UNKNOWN_RANGE),               # range not recorded
    ("missile", 5, True, True, None, gv.UNKNOWN_RANGE),                # reach is irrelevant to a bow
    # Missile-only weapon never uses melee reach, even when reach is True.
    ("missile", 200, True, True, RANGES, gv.OUT_OF_RANGE),
    # 4. Weapons usable either way: confirmed melee reach wins, else missile.
    ("both", 5, True, True, RANGES, gv.MELEE_IN_REACH),
    ("both", 5, False, True, RANGES, gv.MELEE_BLOCKED),
    ("both", 200, True, True, RANGES, gv.MELEE_IN_REACH),              # reach wins over range
    ("both", 60, True, False, RANGES, gv.MISSILE_CLEAR),
    ("both", 60, False, False, RANGES, gv.MISSILE_BLOCKED),
    ("both", 60, True, None, RANGES, gv.MISSILE_CLEAR),                # missile confirmed, reach unknown
    ("both", 200, True, False, RANGES, gv.OUT_OF_RANGE),               # both capabilities ruled out
    ("both", 200, True, None, RANGES, gv.UNKNOWN_RANGE),               # reach not established
    ("both", 60, True, False, None, gv.UNKNOWN_RANGE),                 # missile range not established
])
def test_classification_precedence(mode, distance, los, reach, ranges, expected):
    assert gv.classify(mode, distance, los, reach, ranges) == expected


def test_every_state_is_in_the_documented_set_and_the_http_schema_accepts_it():
    # Nine v1 states plus NOT_SEEN and UNKNOWN_SIGHT (AIDM-DES-018.2.3: an attacker that cannot see its target).
    assert len(set(gv.STATES)) == len(gv.STATES) == 11
    for state in gv.STATES:
        GeoViewerView.model_validate({
            "contract": gv.CONTRACT, "status": "AVAILABLE", "encounter_id": "e", "state_version": 0,
            "relations": [{"actor_id": "a", "targets": [{"actor_id": "b", "state": state}]}]})
    with pytest.raises(ValidationError):
        GeoViewerView.model_validate({
            "contract": gv.CONTRACT, "status": "AVAILABLE", "encounter_id": "e", "state_version": 0,
            "relations": [{"actor_id": "a", "targets": [{"actor_id": "b", "state": "LIT"}]}]})


@pytest.mark.parametrize("ref,expected", [
    ("human.fighter.1", ("Human", "Fighter", 1)),
    ("human.magic-user.3", ("Human", "Magic-User", 3)),
    ("halfling.1", ("Halfling", "Halfling", 1)),
    ("elf.2", ("Elf", "Elf", 2)),
    (None, (None, None, None)), ("", (None, None, None)), ("fighter", (None, None, None)),
    ("elf.fighter.1", (None, None, None)),          # three parts must start with "human"
    ("human.fighter.x", (None, None, None)), ("human..1", (None, None, None)),
    ("a.b.c.d", (None, None, None)),
])
def test_race_class_level_follows_the_engine_convention_and_never_guesses(ref, expected):
    got = gv.describe_class_level(ref)
    assert (got["race"], got["character_class"], got["level"]) == expected


# The viewer must not carry its own copy of the class-level convention: the rules snapshot and the
# viewer read it through class_level_parts, so what the player sees is what the rules resolve.
@pytest.mark.parametrize("ref,message", [
    (None, "Missing supported class-level identity"),
    ("", "Missing supported class-level identity"),
    ("fighter", "Missing supported class-level identity"),
    ("elf.fighter.1", "Missing supported class-level identity"),
    ("a.b.c.d", "Missing supported class-level identity"),
    ("human.fighter.x", "Unsupported class-level identity"),
    ("human.fighter.", "Unsupported class-level identity"),
    ("human.fighter.\u00b2", "Unsupported class-level identity"),  # isdigit() accepts it, int() does not
])
def test_rules_snapshot_and_viewer_reject_class_levels_through_one_parser(ref, message):
    with pytest.raises(UnsupportedRule, match=message):
        class_level_parts(ref)
    with pytest.raises(UnsupportedRule, match=message):
        _actor_class(SimpleNamespace(class_level_ref=ref), "2026-10-18")
    assert gv.describe_class_level(ref) == {"race": None, "character_class": None, "level": None}


@pytest.mark.parametrize("ref,race,klass,level", [
    ("human.fighter.1", "Human", "Fighter", 1),
    ("halfling.1", "Halfling", "Halfling", 1),
])
def test_rules_class_level_key_and_viewer_agree(ref, race, klass, level):
    assert class_level_parts(ref) == (race, klass, level)
    assert (_actor_class(SimpleNamespace(class_level_ref=ref), "2026-10-18")
            == ClassLevelKey("2026-10-18", klass, level))
    shown = gv.describe_class_level(ref)
    assert (shown["race"], shown["character_class"], shown["level"]) == (race, klass, level)


# ── The canonical default (legacy) scene through the real HTTP path ──────────────
def scene_of(view):
    return view["geoviewer"]


def targets(scene, actor_id):
    return next(r["targets"] for r in scene["relations"] if r["actor_id"] == actor_id)


def test_default_scene_over_http_is_complete_versioned_and_validated():
    app, service, _ = make_app()
    with TestClient(app) as client:
        view = start(client)["combat"]
        scene = scene_of(view)
        engine = service._sessions["s1"].engine
        assert scene["contract"] == "aidm.geoviewer.v1" and scene["status"] == "AVAILABLE"
        assert scene["encounter_id"] == view["encounter_id"]
        assert scene["state_version"] == view["state_version"] == engine._version
        assert scene["round"] == view["current_round"] == 1
        assert scene["graph_snapshot_version"] == engine.spatial_provider.snapshot().graph_snapshot_version
        assert scene["unit"] == "ft"
        # Legacy fixture: authored placeholders, and the payload says so.
        assert scene["provenance"] == "SYNTHETIC_LEGACY_COMBAT_FIXTURE"
        assert scene["distance_basis"] == gv.DISTANCE_AUTHORED
        assert scene["illumination"] == {"status": "UNAVAILABLE", "source": "DES-018.2.3"}
        by_id = {c["actor_id"]: c for c in scene["combatants"]}
        assert list(by_id) == ["alho", "evro", "sho-rembo", "orc-01", "orc-02", "orc-03"]
        assert {k: v["role"] for k, v in by_id.items()} == {
            "alho": "PLAYER_CHARACTER", "evro": "ALLIED_NPC", "sho-rembo": "PLAYER_CHARACTER",
            "orc-01": "HOSTILE", "orc-02": "HOSTILE", "orc-03": "HOSTILE"}
        assert [c["name"] for c in scene["combatants"]] == [
            "Alho", "Evro", "Sho-Rembo", "Orc 1", "Orc 2", "Orc 3"]
        assert all(c["status"] == "ACTIVE" for c in scene["combatants"])
        # Positions are exactly the provider's node coordinates.
        nodes = {n.entity_id: n for n in engine.spatial_provider.snapshot().nodes}
        for actor_id, combatant in by_id.items():
            n = nodes[actor_id]
            assert combatant["position"] == {"x_ft": n.x_ft, "y_ft": n.y_ft, "z_ft": n.z_ft}
        # Existing illustrated counters are reused by key; no art means None, not a guess.
        assert [by_id[k]["counter"] for k in by_id] == ["alho", "evro", "sho-rembo", None, None, None]


def test_party_details_are_the_authoritative_player_view_and_opponents_get_none():
    app, service, _ = make_app()
    with TestClient(app) as client:
        scene = scene_of(start(client)["combat"])
        engine = service._sessions["s1"].engine
        rows = {r["actor_id"]: r for r in engine.player_query_actors()}
        by_id = {c["actor_id"]: c for c in scene["combatants"]}
        alho, evro, sho = (by_id[k]["details"] for k in ("alho", "evro", "sho-rembo"))
        assert (alho["race"], alho["character_class"], alho["level"]) == ("Human", "Fighter", 1)
        assert (sho["race"], sho["character_class"], sho["level"]) == ("Halfling", "Halfling", 1)
        assert (alho["hp_current"], alho["hp_max"]) == (8, 8)
        assert (sho["hp_current"], sho["hp_max"]) == (9, 9)
        assert (alho["weapon"], evro["weapon"], sho["weapon"]) == ("Flail", "Longsword", "Handaxe")
        assert alho["weapon_mode"] == "MELEE"
        for actor_id in ("alho", "evro", "sho-rembo"):  # AC is reused, never recomputed
            expected_ac = (rows[actor_id].get("armor_class") or {}).get("value")
            assert by_id[actor_id]["details"]["armor_class"] == expected_ac
            assert by_id[actor_id]["details"]["weapon"] == rows[actor_id]["wielded_weapon"]
        # Where the engine establishes no AC (Alho has no recorded armour) none is invented.
        assert alho["armor_class"] is None and isinstance(evro["armor_class"], int) \
            and isinstance(sho["armor_class"], int)
        for actor_id in ("orc-01", "orc-02", "orc-03"):
            assert by_id[actor_id]["details"] is None


def test_party_lines_are_classified_and_opponent_lines_are_distance_only():
    app, _, _ = make_app()
    with TestClient(app) as client:
        scene = scene_of(start(client)["combat"])
        assert [r["actor_id"] for r in scene["relations"]] == [
            "alho", "evro", "sho-rembo", "orc-01", "orc-02", "orc-03"]
        for attacker in ("alho", "evro", "sho-rembo"):
            row = targets(scene, attacker)
            assert [t["actor_id"] for t in row] == ["orc-01", "orc-02", "orc-03"]
            assert all(t["state"] == gv.MELEE_IN_REACH and t["los"] == "CLEAR"
                       and t["distance_ft"] == 5.0 for t in row)
        for attacker in ("orc-01", "orc-02", "orc-03"):
            row = targets(scene, attacker)
            assert [t["actor_id"] for t in row] == ["alho", "evro", "sho-rembo"]
            assert all(t["state"] == gv.NOT_DISCLOSED and t["los"] is None
                       and t["distance_ft"] == 5.0 for t in row)


def test_payload_never_contains_opponent_private_data():
    app, _, _ = make_app()
    with TestClient(app) as client:
        text = json.dumps(scene_of(start(client)["combat"]))
    for secret in ("Short sword", "shortsword", "UNREVEALED", "hidden_traits", "owner.orc",
                   "armor_class_source", "monster_hd", "save_profile", "movement_profile",
                   "attack_profiles", "standing_orders"):
        assert secret not in text


# ── Authoritative facts change only with the engine's state ─────────────────────
def test_scene_follows_accepted_state_changes_and_marks_the_fallen_without_motion():
    app, service, _ = make_app()
    with TestClient(app) as client:
        first = start(client)["combat"]
        before = scene_of(first)
        reply = act(client, first, "HOLD", action_id="action-1")
        after = scene_of(reply["combat"])
        assert after["state_version"] == reply["combat"]["state_version"] > before["state_version"]
        assert after["encounter_id"] == before["encounter_id"]
        by_id = {c["actor_id"]: c for c in after["combatants"]}
        assert by_id["orc-01"]["status"] == "DOWN"             # Evro's accepted attack
        assert by_id["orc-02"]["status"] == by_id["orc-03"]["status"] == "ACTIVE"
        # No fabricated motion: every position is unchanged.
        old = {c["actor_id"]: c["position"] for c in before["combatants"]}
        assert {k: v["position"] for k, v in by_id.items()} == old
        # A fallen opponent is not a living enemy: nobody gets a line to it.
        for relation in after["relations"]:
            assert "orc-01" not in [t["actor_id"] for t in relation["targets"]]
        assert "orc-01" not in [r["actor_id"] for r in after["relations"]]
        engine = service._sessions["s1"].engine
        assert after == engine.geoviewer_scene()          # read-only: identical when asked again


def test_terminal_encounter_keeps_final_positions_and_has_no_live_lines():
    app, _, _ = make_app()
    with TestClient(app) as client:
        view = start(client)["combat"]
        view = act(client, view, "HOLD", action_id="a1")["combat"]
        view = act(client, view, "HOLD", action_id="a2")["combat"]
        final = act(client, view, "Alho attacks Orc 2 with his flail", action_id="a3")["combat"]
        scene = scene_of(final)
        assert final["terminal"] is True and scene["status"] == "AVAILABLE"
        assert {c["actor_id"]: c["status"] for c in scene["combatants"]} == {
            "alho": "ACTIVE", "evro": "ACTIVE", "sho-rembo": "ACTIVE",
            "orc-01": "DOWN", "orc-02": "DOWN", "orc-03": "DOWN"}
        assert scene["relations"] == []                       # nobody is left to line up


# ── Real computed geometry: distance, reach, LOS straight from the provider ────
def computed_engine():
    return make_engine([6, 2], definition=canonical_computed_scene().encounter)[0]


def test_computed_scene_uses_provider_facts_and_says_distances_are_measured():
    engine = computed_engine()
    scene = engine.geoviewer_scene()
    GeoViewerView.model_validate(scene)
    assert scene["distance_basis"] == gv.DISTANCE_COMPUTED
    assert scene["provenance"] == "SYNTHETIC_COMPUTED_TEST"
    provider = engine.spatial_provider
    version = provider.snapshot().graph_snapshot_version
    assert scene["graph_snapshot_version"] == version
    alho = {t["actor_id"]: t for t in targets(scene, "alho")}
    for foe in ("orc-01", "orc-02", "orc-03"):                       # never recomputed here
        facts = provider.get_facts("alho", foe, expected_version=version)
        assert alho[foe]["distance_ft"] == pytest.approx(facts.distance_ft, abs=1e-6)
        assert alho[foe]["los"] == ("CLEAR" if facts.has_line_of_sight else "BLOCKED")
    # Flail: only Orc 1 (5 ft) is inside reach; the diagonal orcs are confirmed out of reach.
    assert alho["orc-01"]["state"] == gv.MELEE_IN_REACH and alho["orc-01"]["distance_ft"] == 5.0
    assert alho["orc-02"]["state"] == gv.OUT_OF_RANGE and alho["orc-02"]["distance_ft"] == 7.071068
    assert alho["orc-03"]["state"] == gv.OUT_OF_RANGE and alho["orc-03"]["distance_ft"] == 11.18034
    assert engine._melee_eligible("alho", "orc-01") and not engine._melee_eligible("alho", "orc-02")


class _Wrapped:
    """Delegating provider double used to withhold or invalidate specific facts."""
    def __init__(self, inner, *, drop_los=False, drop_reach=False, stale=False, fail=()):
        self.inner, self.drop_los, self.drop_reach, self.stale, self.fail = inner, drop_los, drop_reach, stale, fail
        self.calls = []

    def snapshot(self):
        result = self.inner.snapshot()
        self.calls.append(("snapshot", result.graph_snapshot_version))
        return result

    def _wrap(self, fact):
        changes = {}
        if self.drop_los:
            changes["has_line_of_sight"] = None
        if self.drop_reach:
            changes["melee_eligible"] = None
        return replace(fact, **changes) if changes else fact

    def get_facts(self, a, b, expected_version=None):
        self.calls.append(("facts", a, b, expected_version))
        if self.stale or (a, b) in self.fail:
            raise SpatialError(SpatialErrorCode.STALE_VERSION, "stale or unavailable")
        return self._wrap(self.inner.get_facts(a, b, expected_version=expected_version))

    def get_relation(self, a, b, expected_version=None):
        self.calls.append(("relation", a, b, expected_version))
        if self.stale or (a, b) in self.fail:
            raise SpatialError(SpatialErrorCode.STALE_VERSION, "stale or unavailable")
        return self._wrap(self.inner.get_relation(a, b, expected_version=expected_version))

    def __getattr__(self, name):
        return getattr(self.inner, name)


def test_unknown_los_is_never_shown_as_clear_or_blocked():
    engine = computed_engine()
    engine.spatial_provider = _Wrapped(engine.spatial_provider, drop_los=True)
    row = {t["actor_id"]: t for t in targets(engine.geoviewer_scene(), "alho")}
    assert row["orc-01"]["state"] == gv.UNKNOWN_LOS and row["orc-01"]["los"] == "UNKNOWN"
    assert row["orc-02"]["state"] == gv.OUT_OF_RANGE and row["orc-02"]["los"] == "UNKNOWN"


def test_unknown_reach_is_never_shown_as_in_reach_or_out_of_reach():
    engine = computed_engine()
    engine.spatial_provider = _Wrapped(engine.spatial_provider, drop_reach=True)
    row = {t["actor_id"]: t for t in targets(engine.geoviewer_scene(), "alho")}
    assert {t["state"] for t in row.values()} == {gv.UNKNOWN_RANGE}
    assert all(t["distance_ft"] is not None for t in row.values())     # distance is still a fact


def test_a_pair_the_provider_cannot_answer_is_unknown_not_guessed():
    engine = computed_engine()
    engine.spatial_provider = _Wrapped(engine.spatial_provider, fail={("alho", "orc-02")})
    row = {t["actor_id"]: t for t in targets(engine.geoviewer_scene(), "alho")}
    assert row["orc-02"] == {"actor_id": "orc-02", "distance_ft": None, "los": "UNKNOWN",
                             "state": gv.UNKNOWN_RANGE}
    assert row["orc-01"]["state"] == gv.MELEE_IN_REACH


def test_every_pair_is_read_at_the_one_graph_version_that_labels_the_scene():
    engine = computed_engine()
    wrapper = _Wrapped(engine.spatial_provider)
    engine.spatial_provider = wrapper
    scene = engine.geoviewer_scene()
    version = scene["graph_snapshot_version"]
    pinned = {c[3] for c in wrapper.calls if c[0] in ("facts", "relation")}
    assert pinned == {version}
    # A provider that has moved on is refused, never mixed into the picture.
    stale = _Wrapped(engine.spatial_provider.inner, stale=True)
    engine.spatial_provider = stale
    mixed = engine.geoviewer_scene()
    assert all(t["distance_ft"] is None and t["state"] == gv.UNKNOWN_RANGE
               for r in mixed["relations"] if r["actor_id"] in ("alho", "evro", "sho-rembo")
               for t in r["targets"])


# ── Weapon identity and range: legacy missile fixture and PEQUOD-style ranges ──
def missile_scene(*, extended=False, edit=lambda f, s: (f, s)):
    engine, _ = make_missile_engine(extended=extended, edit=edit)
    scene = engine.geoviewer_scene()
    GeoViewerView.model_validate(scene)
    return engine, scene


def test_shortbow_range_and_clear_line_of_sight_are_green():
    engine, scene = missile_scene()
    sho = next(c for c in scene["combatants"] if c["actor_id"] == "sho-rembo")["details"]
    assert sho["weapon"] == "Shortbow" and sho["weapon_mode"] == "MISSILE"
    row = {t["actor_id"]: t for t in targets(scene, "sho-rembo")}
    # Authored distances 10 / 50 / 120 ft, shortbow bands 50 / 100 / 150.
    assert [(t["distance_ft"], t["state"]) for t in row.values()] == [
        (10.0, gv.MISSILE_CLEAR), (50.0, gv.MISSILE_CLEAR), (120.0, gv.MISSILE_CLEAR)]
    # Melee users in the same scene keep their melee reading.
    assert {t["state"] for t in targets(scene, "alho")} == {gv.MELEE_IN_REACH}


def with_edges(change):
    def edit(fixture, scene):
        ground = fixture.definition.battleground
        snap = ground.spatial_snapshot
        edges = tuple(change(e) for e in snap.edges)
        ground = replace(ground, spatial_snapshot=replace(snap, edges=edges))
        return replace(fixture, definition=replace(fixture.definition, battleground=ground)), scene
    return edit


def test_blocked_line_of_sight_is_red_and_range_exceeded_is_grey():
    def change(edge):
        pair = {edge.entity_a, edge.entity_b}
        if pair == {"sho-rembo", "orc-02"}:
            return replace(edge, has_line_of_sight=False)             # 50 ft, blocked
        if pair == {"sho-rembo", "orc-03"}:
            return replace(edge, distance_ft=151)                     # beyond the 150 ft band
        return edge
    _, scene = missile_scene(edit=with_edges(change))
    row = {t["actor_id"]: t for t in targets(scene, "sho-rembo")}
    assert row["orc-01"]["state"] == gv.MISSILE_CLEAR
    assert (row["orc-02"]["state"], row["orc-02"]["los"]) == (gv.MISSILE_BLOCKED, "BLOCKED")
    assert (row["orc-03"]["state"], row["orc-03"]["distance_ft"]) == (gv.OUT_OF_RANGE, 151.0)


def test_dagger_melee_reach_wins_otherwise_throwing_range_decides():
    def change(edge):
        pair = {edge.entity_a, edge.entity_b}
        if pair == {"ralt", "orc-01"}:
            return replace(edge, distance_ft=5, melee_eligible=True)    # in reach
        if pair == {"ralt", "orc-03"}:
            return replace(edge, distance_ft=31)                        # beyond the 30 ft band
        return edge
    _, scene = missile_scene(extended=True, edit=with_edges(change))
    ralt = next(c for c in scene["combatants"] if c["actor_id"] == "ralt")["details"]
    assert (ralt["weapon"], ralt["weapon_mode"]) == ("Dagger", "MELEE_OR_MISSILE")
    row = {t["actor_id"]: t for t in targets(scene, "ralt")}
    assert (row["orc-01"]["state"], row["orc-01"]["distance_ft"]) == (gv.MELEE_IN_REACH, 5.0)
    assert (row["orc-02"]["state"], row["orc-02"]["distance_ft"]) == (gv.MISSILE_CLEAR, 20.0)
    assert (row["orc-03"]["state"], row["orc-03"]["distance_ft"]) == (gv.OUT_OF_RANGE, 31.0)


def test_missing_range_table_entry_is_unknown_range_not_out_of_range(monkeypatch):
    monkeypatch.setattr(gv, "LEGACY_MISSILE_RANGES", {})
    _, scene = missile_scene()
    assert {t["state"] for t in targets(scene, "sho-rembo")} == {gv.UNKNOWN_RANGE}


def test_unestablished_weapon_is_explicit(monkeypatch):
    app, service, _ = make_app()
    with TestClient(app) as client:
        start(client)
        engine = service._sessions["s1"].engine
        monkeypatch.setattr(engine, "player_query_actors", lambda: ())   # loadout not authorised
        scene = engine.geoviewer_scene()
        assert {t["state"] for t in targets(scene, "alho")} == {gv.UNKNOWN_WEAPON}
        alho = next(c for c in scene["combatants"] if c["actor_id"] == "alho")["details"]
        assert alho["weapon"] is None and alho["weapon_mode"] is None and alho["armor_class"] is None


def test_pequod_missile_ranges_are_the_recorded_bands_and_never_invented():
    from aidm.combat.state import EquipmentRef
    from aidm.test.test_pequod_combat_rules import load, roster  # reviewed-rule test fixture
    actor = replace(roster()[0], equipped_items=(
        EquipmentRef("dagger", "Dagger", "TEST_ONLY"), EquipmentRef("shortbow", "Bow", "TEST_ONLY"),
        EquipmentRef("plate", "Plate", "TEST_ONLY")))
    snapshot = load(actors=(actor,))
    assert snapshot.missile_ranges("shortbow") == (50, 100, 150)
    assert snapshot.missile_ranges("dagger") == (10, 20, 30)
    # Same row the shot rules read: the accessor adds no rule of its own.
    assert snapshot.missile_range("shortbow", 150, target_immobile=False) == ("LONG", -1)
    with pytest.raises(Exception):
        snapshot.missile_ranges("plate")              # no recorded missile ranges
    assert gv._missile_ranges(snapshot, "shortbow") == (50, 100, 150)
    assert gv._missile_ranges(snapshot, "plate") is None
    assert gv._missile_ranges(snapshot, "not-loaded") is None


# ── Privacy: hidden and withdrawn opponents, bounds, failure containment ────────
def mixed_fixture(*, hidden=True, extra_hostiles=0, extra_party=0):
    original = canonical_three_vs_three().encounter
    foe_template = original.opposing_forces[0].side.members[0]
    party_template = original.party.side.members[0]
    foes = list(original.opposing_forces[0].side.members)
    secret = replace(foes[2], publicly_visible=not hidden, display_name="Secret Shade")
    foes[2] = secret
    for i in range(extra_hostiles):
        foes.append(replace(foe_template, encounter_actor_id=f"extra-foe-{i:02d}",
                            display_name=f"Extra Foe {i}"))
    heroes = list(original.party.side.members)
    for i in range(extra_party):
        heroes.append(replace(party_template, encounter_actor_id=f"extra-hero-{i:02d}",
                              display_name=f"Extra Hero {i}",
                              source_ref=f"synthetic.character.extra-hero-{i:02d}"))
    party = replace(original.party, side=replace(original.party.side, members=tuple(heroes)))
    force = original.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(foes)),
                    groups=(replace(force.groups[0], member_actor_ids=tuple(f.encounter_actor_id for f in foes)),))
    ground = original.battleground
    everyone = (*heroes, *foes)
    ground = replace(
        ground,
        initial_placements=tuple(replace(ground.initial_placements[0], actor_id=a.encounter_actor_id)
                                 for a in everyone),
        melee_relations=tuple(MeleeEligibility(h.encounter_actor_id, f.encounter_actor_id, True)
                              for h in heroes for f in foes))
    definition = replace(original, party=party, opposing_forces=(force,), battleground=ground)
    profile = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True)
    return BattleFixture(f"geo-test-{len(heroes)}v{len(foes)}", definition,
                         prepare_dice(definition, profile), profile)


def engine_for(fixture):
    from aidm.combat.dice import FixedRollSource
    source = FixedRollSource((6, 2, 1, 1))
    service = CombatSessionService(battle_fixtures=(fixture,), roll_source_factory=lambda: source)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service)
    with TestClient(app) as client:
        view = client.post("/api/turn", json={"session_id": "s1", "correlation_id": "c1",
                                              "combat": {"kind": "START", "fixture_id": fixture.fixture_id}}).json()
        assert view["status"] == "NEEDS_PLAYER_INPUT", view
        return service._sessions["s1"].engine, view["combat"]


def test_a_hidden_opponent_is_absent_from_every_part_of_the_payload():
    engine, view = engine_for(mixed_fixture(hidden=True))
    scene = view["geoviewer"]
    text = json.dumps(scene)
    assert "Secret Shade" not in text and "orc-03" not in text
    assert [c["actor_id"] for c in scene["combatants"]] == ["alho", "evro", "sho-rembo", "orc-01", "orc-02"]
    for relation in scene["relations"]:
        assert "orc-03" not in [t["actor_id"] for t in relation["targets"]]
    assert "orc-03" not in [r["actor_id"] for r in scene["relations"]]
    # Once revealed by the authoritative flag it appears, with the same schema.
    shown = engine_for(mixed_fixture(hidden=False))[1]["geoviewer"]
    assert "orc-03" in [c["actor_id"] for c in shown["combatants"]]


def test_a_withdrawn_opponent_is_not_drawn_where_it_no_longer_is(monkeypatch):
    engine, _ = engine_for(mixed_fixture(hidden=False))
    original = engine.player_view

    def withdrawn_view():
        view = original()
        view["actors"] = [dict(a, withdrawn=True) if a["actor_id"] == "orc-02" else a for a in view["actors"]]
        return view
    monkeypatch.setattr(engine, "player_view", withdrawn_view)
    scene = engine.geoviewer_scene()
    assert "orc-02" not in [c["actor_id"] for c in scene["combatants"]]
    assert all("orc-02" not in [t["actor_id"] for t in r["targets"]] for r in scene["relations"])
    assert "orc-02" not in [r["actor_id"] for r in scene["relations"]]


@pytest.mark.parametrize("party,foes", [(3, 3), (4, 8), (6, 6), (12, 28)])
def test_arbitrary_roster_sizes_with_downed_combatants(party, foes):
    engine, view = engine_for(mixed_fixture(hidden=False, extra_party=party - 3, extra_hostiles=foes - 3))
    scene = view["geoviewer"]
    assert scene["status"] == "AVAILABLE"
    assert len(scene["combatants"]) == party + foes
    assert len({c["actor_id"] for c in scene["combatants"]}) == party + foes
    # Every living party member lines up every living foe, and the reverse.
    assert sum(len(r["targets"]) for r in scene["relations"]) == 2 * party * foes
    # Down one hero and one foe through authoritative HP, then rebuild.
    engine._hp["alho"] = 0
    engine._hp["orc-01"] = 0
    after = engine.geoviewer_scene()
    GeoViewerView.model_validate(after)
    status = {c["actor_id"]: c["status"] for c in after["combatants"]}
    assert status["alho"] == status["orc-01"] == "DOWN"
    assert sum(len(r["targets"]) for r in after["relations"]) == 2 * (party - 1) * (foes - 1)
    assert "alho" not in [r["actor_id"] for r in after["relations"]]
    assert all("orc-01" not in [t["actor_id"] for t in r["targets"]] for r in after["relations"])


def test_smaller_rosters_one_pc_and_a_few_foes():
    engine, _ = engine_for(mixed_fixture(hidden=False))
    scene = engine.geoviewer_scene()
    engine._hp.update({"evro": 0, "sho-rembo": 0, "orc-03": 0})      # leaves Alho against two orcs
    scene = engine.geoviewer_scene()
    assert [r["actor_id"] for r in scene["relations"]] == ["alho", "orc-01", "orc-02"]
    assert [t["actor_id"] for t in targets(scene, "alho")] == ["orc-01", "orc-02"]
    engine._hp.update({"orc-01": 0, "orc-02": 0})                    # nobody left to line up
    scene = engine.geoviewer_scene()
    assert scene["relations"] == [] and len(scene["combatants"]) == 6


def test_oversized_roster_is_refused_explicitly_not_truncated(monkeypatch):
    engine, _ = engine_for(mixed_fixture(hidden=False))
    monkeypatch.setattr(gv, "MAX_COMBATANTS", 5)
    scene = engine.geoviewer_scene()
    assert scene["status"] == "UNAVAILABLE" and scene["reason"] == "TOO_MANY_COMBATANTS:6>5"
    assert "combatants" not in scene and "relations" not in scene
    GeoViewerView.model_validate(scene)


def test_a_scene_that_cannot_be_built_never_breaks_the_combat_reply(monkeypatch):
    def boom(_engine):
        raise RuntimeError("synthetic builder failure")
    monkeypatch.setattr(gv, "build_scene", boom)
    app, _, _ = make_app()
    with TestClient(app) as client:
        reply = start(client)
        scene = reply["combat"]["geoviewer"]
        assert reply["status"] == "NEEDS_PLAYER_INPUT"                   # combat itself is unaffected
        assert scene["status"] == "UNAVAILABLE" and scene["reason"] == "SCENE_BUILD_FAILED"
        assert scene["state_version"] == reply["combat"]["state_version"]
        assert "synthetic builder failure" not in json.dumps(reply)      # nothing internal leaks


def test_building_a_scene_is_read_only_and_consumes_no_dice():
    app, service, sources = make_app()
    with TestClient(app) as client:
        view = start(client)["combat"]
        engine = service._sessions["s1"].engine
        before = (engine.snapshot(), engine.journal(), engine.spatial_provider.snapshot(), sources[0].cursor)
        for _ in range(3):
            engine.geoviewer_scene()
        assert (engine.snapshot(), engine.journal(), engine.spatial_provider.snapshot(), sources[0].cursor) == before
        assert view["geoviewer"]["state_version"] == engine.snapshot()["version"]
