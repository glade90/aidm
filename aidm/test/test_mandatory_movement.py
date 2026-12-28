"""AIDM-DES-018.7.4: playable combat always has movement; there is no stationary fallback. SQL doubles only."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from aidm import b1_live, local_release, local_runtime
from aidm.b1_fixtures import read_candidates
from aidm.b1_live import prepare_reviewed_battles
from aidm.catalogue import NotPlayable
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import NarrationPolicy, Transport
from aidm.config import load_config
from aidm.movement_live import MOVEMENT_FIXTURE_ID, prepare_playable_fixtures
from aidm.movement_review_draft import main as draft_main, migrate_spatial_config
from aidm.spatial_config import REMEDIES, SpatialDataRequired, classify, spatial_issues
from aidm.test.test_all_b1_movement import OrdinaryModifierDouble, approved, inputs
from aidm.web.app import create_chat_app
from fastapi.testclient import TestClient

SOURCES = tuple(c.source_id for c in read_candidates())
SELECTORS = (*(c.fixture_id for c in read_candidates()), MOVEMENT_FIXTURE_ID)


def owner_file():
    """A complete private review as the owner stores it (without the reference versions the release pins itself)."""
    return {k: v for k, v in approved(inputs()[2]).items() if k != "combat_reference"}


def legacy(state):
    config = owner_file()
    config.pop("movement_reviews")
    if state == "LEGACY_STATIONARY":
        config.pop("movement_review")
    return config


@pytest.fixture(scope="module")
def playable():
    query, base, config = inputs()
    config = approved(config)
    _, results = prepare_reviewed_battles(query, config)
    stationary = tuple(r.fixture for r in results)
    fixtures = prepare_playable_fixtures(query, config, stationary)
    base.closed = True
    return stationary, fixtures


def service(fixtures, **options):
    return CombatSessionService(**{**dict(
        whole_party=True, party_plan_agent=Transport([]).agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: FixedRollSource((6, 3, *([20] * 30))), battle_fixtures=fixtures,
        require_authoritative_rules=True, fixture_modifier_policy=OrdinaryModifierDouble()), **options})


# --- the switch is gone ---------------------------------------------------------------------------------------------

def damage(kind):
    """(config, expected first diagnostic) for one missing or invalid piece of spatial data."""
    config = legacy(kind) if kind.startswith("LEGACY") else owner_file()
    s12 = config.get("movement_reviews", {}).get("S12", {})
    ref = config.get("movement_review", {})
    reviews = config.get("movement_reviews", {})
    if kind.startswith("LEGACY"):
        expected = "SPATIAL_REVIEWS_MISSING movement_reviews"
    elif kind == "no reference":
        config.pop("movement_review"); expected = "SPATIAL_REFERENCE_MISSING movement_review"
    elif kind == "partial set":
        reviews.pop("S20"); expected = "SPATIAL_SOURCE_MISSING movement_reviews.S20"
    elif kind == "empty set":
        reviews.clear(); expected = "SPATIAL_SOURCE_MISSING movement_reviews.S12"
    elif kind == "null set":
        config["movement_reviews"] = None; expected = "SPATIAL_REVIEW_INVALID movement_reviews"
    elif kind == "null review":
        reviews["S12"] = None; expected = "SPATIAL_REVIEW_INVALID movement_reviews.S12"
    elif kind == "unknown source":
        reviews["private-name"] = deepcopy(s12); expected = "SPATIAL_SOURCE_UNEXPECTED movement_reviews"
    elif kind == "wrong source":
        s12["source_id"] = "S15"; expected = "SPATIAL_SOURCE_MISMATCH movement_reviews.S12.source_id"
    elif kind == "unhashable source":
        s12["source_id"] = ["S12"]; expected = "SPATIAL_SOURCE_MISMATCH movement_reviews.S12.source_id"
    elif kind == "old profile":
        s12["profile_revision"] = "v1.2"; expected = "SPATIAL_PROFILE_UNSUPPORTED movement_reviews.S12.profile_revision"
    elif kind == "unapproved scene":
        s12["scene_review_ref"] = None; expected = "SPATIAL_APPROVAL_MISSING movement_reviews.S12.scene_review_ref"
    elif kind == "unapproved party":
        s12["party_review_ref"] = ""; expected = "SPATIAL_APPROVAL_MISSING movement_reviews.S12.party_review_ref"
    elif kind == "unapproved coins":
        s12["actors"]["evro"]["mock_encumbrance_ref"] = None
        expected = "SPATIAL_APPROVAL_MISSING movement_reviews.S12.actors.evro.mock_encumbrance_ref"
    elif kind == "shared scene receipt":
        reviews["S15"]["scene_review_ref"] = s12["scene_review_ref"]
        expected = "SPATIAL_APPROVAL_DUPLICATE movement_reviews.S15.scene_review_ref"
    elif kind == "no position":
        s12["positions"].pop("alho"); expected = "SPATIAL_POSITION_MISSING movement_reviews.S12.positions.alho"
    elif kind == "foreign position":
        s12["positions"]["private-name"] = {"xyz": [0, 0, 0], "orientation_degrees": 0}
        expected = "SPATIAL_POSITION_UNEXPECTED movement_reviews.S12.positions"
    elif kind == "out of bounds":
        s12["positions"]["alho"]["xyz"] = [1000, 0, 0]
        expected = "SPATIAL_POSITION_INVALID movement_reviews.S12.positions.alho"
    elif kind == "not a number":
        s12["positions"]["alho"]["xyz"] = [float("nan"), 0, 0]
        expected = "SPATIAL_POSITION_INVALID movement_reviews.S12.positions.alho"
    elif kind == "huge number":
        s12["positions"]["alho"]["xyz"] = [10 ** 400, 0, 0]
        expected = "SPATIAL_POSITION_INVALID movement_reviews.S12.positions.alho"
    elif kind == "no bounds":
        s12["upper"] = None; expected = "SPATIAL_BOUNDS_INVALID movement_reviews.S12.lower/upper"
    elif kind == "reference position":
        ref["positions"].pop("evro"); expected = "SPATIAL_POSITION_MISSING movement_review.positions.evro"
    else:
        raise AssertionError(kind)
    return config, expected


FAULTS = ("LEGACY_STATIONARY", "LEGACY_REFERENCE_ONLY", "no reference", "partial set", "empty set", "null set",
          "null review", "unknown source", "wrong source", "unhashable source", "old profile", "unapproved scene",
          "unapproved party", "unapproved coins", "shared scene receipt", "no position", "foreign position",
          "out of bounds", "not a number", "huge number", "no bounds", "reference position")


@pytest.mark.parametrize("kind", FAULTS)
def test_every_missing_or_invalid_spatial_input_blocks_the_managed_runtime_before_any_database_read(
        monkeypatch, tmp_path, kind):
    from aidm import catalogue
    config, expected = damage(kind)
    monkeypatch.setenv("COMPUTERNAME", "PEQUOD")

    def no_sql(*a):
        raise AssertionError("the file alone decides this")
    monkeypatch.setattr(catalogue, "SqlServerReader", lambda factory: no_sql)
    review = tmp_path / "review.json"
    review.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(local_runtime.RuntimeBlocked) as blocked:
        local_runtime._compose_app(SimpleNamespace(live_llm=True), None, review, "driver", None)
    assert str(blocked.value) == expected
    fixes = [line for line in blocked.value.details if line.startswith("  fix: ")]
    assert fixes and "  fix: " + REMEDIES[expected.split()[0]] == fixes[0]
    assert "private-name" not in str(blocked.value) + "".join(blocked.value.details)
    # The release controller refuses the same file with the same words before it touches the running build.
    with pytest.raises(local_release.Blocked) as refused:
        local_release.reviewed_spec({}, review, "driver")
    assert (str(refused.value), refused.value.details) == (expected, blocked.value.details)


@pytest.mark.parametrize("config", [None, [], "x"])
def test_a_file_that_is_not_a_review_object_is_reported_not_crashed_on(config):
    assert [str(i) for i in spatial_issues(config)] == ["SPATIAL_REVIEW_INVALID review-file"]


def test_geometry_and_source_rejections_name_the_battle():
    query, _, config = inputs()
    config = approved(config)
    _, results = prepare_reviewed_battles(query, config)
    stationary = tuple(r.fixture for r in results)
    overlap = deepcopy(config)
    overlap["movement_reviews"]["S16"]["positions"]["alho"] = deepcopy(
        overlap["movement_reviews"]["S16"]["positions"]["evro"])
    assert spatial_issues(overlap) == (), "only the geometry rules can see an overlap"
    dated = deepcopy(config)
    dated["movement_review"]["actors"]["alho"]["hp_current"] = 999
    for broken, where in ((overlap, "movement_reviews.S16"), (dated, "movement_review")):
        with pytest.raises(SpatialDataRequired) as blocked:
            prepare_playable_fixtures(query, broken, stationary)
        assert str(blocked.value) == "SPATIAL_REVIEW_REJECTED " + where
        assert blocked.value.issues[0].reason
    with pytest.raises(NotPlayable, match="five-source set"):
        prepare_playable_fixtures(query, config, stationary[:4])


def test_a_database_outage_is_not_reported_as_a_spatial_fault():
    query, _, config = inputs()
    config = approved(config)
    _, results = prepare_reviewed_battles(query, config)

    def down(sql, params):
        raise ConnectionError("server unavailable")
    with pytest.raises(ConnectionError):
        prepare_playable_fixtures(down, config, tuple(r.fixture for r in results))


def test_the_managed_runtime_never_serves_a_live_game_without_the_review_file():
    with pytest.raises(local_runtime.RuntimeBlocked, match="^AUTHORITATIVE_REVIEW_REQUIRED$"):
        local_runtime._compose_app(SimpleNamespace(live_llm=True), None, None, "driver", None)


@pytest.mark.parametrize("settings", [dict(live_llm=False), dict(live_llm=True, lighting_lab=True), dict(live_llm=True, spell_lab=True)])
def test_the_offline_smoke_and_the_explicit_labs_still_start_without_a_review(monkeypatch, settings):
    from aidm.web import app
    monkeypatch.setattr(app, "create_chat_app", lambda **kw: kw)
    served = local_runtime._compose_app(SimpleNamespace(**settings), None, None, "driver", None)
    assert served["battle_fixtures"] == () and served["require_authoritative_rules"] is False


# --- the service has the same rule, whatever composed it ------------------------------------------------------------

def test_the_authoritative_service_refuses_any_battle_without_movement(playable):
    stationary, fixtures = playable
    assert service(fixtures).public_fixture_options()
    for bad in (stationary, (*fixtures[1:], stationary[0])):
        with pytest.raises(ValueError, match="Reviewed movement required"):
            service(bad)
    assert not service(fixtures)._eligible("owner-canonical-3v3-fixture-v1"), "the stationary 3 v 3 is unreachable"


def test_all_five_selectors_and_the_reference_are_ready_movement_battles(playable):
    stationary, fixtures = playable
    assert tuple(f.fixture_id for f in fixtures) == SELECTORS
    assert {f.status for f in stationary} == {"TEST_ONLY"} and {f.status for f in fixtures} == {"READY"}
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service(fixtures))
    with TestClient(app) as client:
        page = client.get("/chat").text
        assert all(page.count(f'value="{ident}"') == 1 for ident in SELECTORS)
        # The page the release controller reads after a start.
        assert _count(page) == local_release.MOVEMENT_BATTLES == 6
        for n, ident in enumerate(SELECTORS):
            view = client.post("/api/turn", json={"session_id": f"s{n}",
                               "combat": {"kind": "START", "fixture_id": ident}}).json()["combat"]
            assert view["fixture_status"] == "READY", ident
        refused = client.post("/api/turn", json={"session_id": "other", "combat": {"kind": "START"}}).json()
        assert refused["status"] == "BLOCKED", "no fixture named: the stationary default is not a fallback"


@pytest.mark.parametrize("ident", SELECTORS)
def test_distant_melee_cannot_execute_without_contact(playable, ident):
    engine = service(playable[1])._fresh_encounter("s-" + ident, ident).engine
    foes = tuple(a.encounter_actor_id for a in engine.definition.opposing_forces[0].side.members)
    party = tuple(a.encounter_actor_id for a in engine.definition.party.members)
    for actor in (*party, *foes):
        intent = engine.preflight_attack(actor, "ATTACK_MELEE", engine._wielded_refs[actor])
        assert not engine.legal_intent_targets(intent), (ident, actor, "starts out of contact")
    intents = tuple(engine.preflight_attack(
        a.encounter_actor_id, "ATTACK_MELEE" if a.encounter_actor_id == "alho" else "HOLD",
        engine._wielded_refs["alho"] if a.encounter_actor_id == "alho" else None,
        provenance="EXPLICIT" if a.controller.value == "HUMAN" else "AGENT") for a in engine.definition.members)
    targets = {a.encounter_actor_id: foes[0] if a.encounter_actor_id == "alho" else None
               for a in engine.definition.members}
    before = len(engine.journal())
    with pytest.raises(ValueError):
        engine.accept_managed_round(intents, targets, original_text="Alho attacks from where he stands.",
                                    correlation_id="distant", moves=())
    assert len(engine.journal()) == before, "nothing was rolled or committed"


# --- the launcher ---------------------------------------------------------------------------------------------------

def launcher(monkeypatch, tmp_path, config):
    query = inputs()[0]
    monkeypatch.setattr(b1_live, "_local_reader", lambda server, driver: (query, "a" * 40))
    review = tmp_path / "review.json"
    review.write_text(json.dumps(config), encoding="utf-8")
    return ["check", "--review", str(review)]


def test_the_launcher_reports_six_movement_battles_for_a_complete_file(monkeypatch, tmp_path, capsys):
    assert b1_live.main(launcher(monkeypatch, tmp_path, owner_file())) == 0
    out = capsys.readouterr().out
    assert "SPATIAL READY 6/6" in out and "STATIONARY" not in out
    assert all(f"{ident} READY MOVEMENT" in out for ident in SELECTORS)


def test_the_launcher_blocks_a_legacy_file_even_though_its_sources_are_ready(monkeypatch, tmp_path, capsys):
    argv = launcher(monkeypatch, tmp_path, legacy("LEGACY_STATIONARY"))
    assert b1_live.main(argv) == 1 and b1_live.main(["serve", *argv[1:]]) == 1
    out = capsys.readouterr().out
    assert "SOURCE REVIEWS READY 5/5" in out and "BLOCKED SPATIAL_REVIEWS_MISSING movement_reviews" in out
    assert "--migrate" in out and "SPATIAL READY" not in out
    with pytest.raises(SystemExit):
        b1_live.main([*argv, "--minimum-ready", "2"])


def test_the_launcher_reports_a_source_that_is_not_ready_first(monkeypatch, tmp_path, capsys):
    config = owner_file()
    config["reviews"]["S12"]["source_review_ref"] = None
    assert b1_live.main(launcher(monkeypatch, tmp_path, config)) == 1
    out = capsys.readouterr().out
    assert "S12 SOURCE UNSUPPORTED PRIVATE_REVIEW_INVALID" in out and "BLOCKED REVIEWED_FIXTURES_NOT_READY" in out


# --- migration ------------------------------------------------------------------------------------------------------

def partial():
    config = owner_file()
    del config["movement_reviews"]["S15"], config["movement_reviews"]["S25"]
    return config


@pytest.mark.parametrize("config,state,added", [
    (legacy("LEGACY_STATIONARY"), "LEGACY_STATIONARY", SOURCES),
    (legacy("LEGACY_REFERENCE_ONLY"), "LEGACY_REFERENCE_ONLY", SOURCES),
    (partial(), "INCOMPLETE", ("S15", "S25"))], ids=["stationary", "reference-only", "partial"])
def test_migration_drafts_only_what_is_missing_and_approves_nothing(tmp_path, capsys, config, state, added):
    original, draft = tmp_path / "review.json", tmp_path / "draft.json"
    original.write_text(json.dumps(config), encoding="utf-8")
    raw = original.read_bytes()
    assert draft_main(["--check", "--review", str(original)]) == 1
    assert "SPATIAL CONFIG " + state in capsys.readouterr().out
    assert draft_main(["--migrate", "--review", str(original), "--output", str(draft)]) == 0
    assert original.read_bytes() == raw
    proposal = json.loads(draft.read_text(encoding="utf-8"))
    for key, value in config.items():
        if key != "movement_reviews":
            assert proposal[key] == value, key
    for ident, review in config.get("movement_reviews", {}).items():
        assert proposal["movement_reviews"][ident] == review, "an approved review is copied unchanged"
    # The only thing left to do is the human approval of what was added.
    issues = spatial_issues(proposal)
    assert {i.code for i in issues} == {"SPATIAL_APPROVAL_MISSING"}
    named = {i.where.split(".")[1] for i in issues if i.where.startswith("movement_reviews.")}
    assert named == set(added)
    assert classify(proposal) == "INCOMPLETE"
    # Never overwritten, by either name.
    assert draft_main(["--migrate", "--review", str(original), "--output", str(draft)]) == 1
    assert draft_main(["--migrate", "--review", str(original), "--output", str(original)]) == 1
    assert original.read_bytes() == raw


def test_a_migrated_and_approved_legacy_file_admits_all_six_battles():
    query, _, config = inputs()
    old = {k: v for k, v in config.items() if k != "movement_review"}
    proposal = migrate_spatial_config(old)
    for ident, review in (*proposal["movement_reviews"].items(), ("reference", proposal["movement_review"])):
        review.update(scene_review_ref="offline.scene." + ident, party_review_ref="offline.party." + ident)
        for actor in review["actors"].values():
            actor["mock_encumbrance_ref"] = "offline.cn"
    assert classify(proposal) == "COMPLETE"
    _, results = prepare_reviewed_battles(query, proposal)
    fixtures = prepare_playable_fixtures(query, proposal, tuple(r.fixture for r in results))
    assert tuple(f.fixture_id for f in fixtures) == SELECTORS and {f.status for f in fixtures} == {"READY"}


def test_migration_refuses_what_it_cannot_do_safely(tmp_path, capsys):
    for config in (owner_file(), None, {"movement_reviews": None}):
        with pytest.raises(NotPlayable):
            migrate_spatial_config(config)
    old_reference = legacy("LEGACY_REFERENCE_ONLY")
    old_reference["movement_review"]["profile_revision"] = "v1.2"
    review, out = tmp_path / "r.json", tmp_path / "o.json"
    review.write_text(json.dumps(old_reference), encoding="utf-8")
    assert draft_main(["--migrate", "--review", str(review), "--output", str(out)]) == 1
    assert "Current v1.3 reference review required" in capsys.readouterr().out and not out.exists()
    for argv in (["--migrate"], ["--check", "--all-five"], ["--check", "--migrate"]):
        with pytest.raises(SystemExit):
            draft_main(["--review", str(review), *argv])
    review.write_text(json.dumps(owner_file()), encoding="utf-8")
    capsys.readouterr()
    assert draft_main(["--check", "--review", str(review)]) == 0
    assert "COMPLETE" in capsys.readouterr().out


# --- the release controller -----------------------------------------------------------------------------------------

def _count(page):
    original = local_release.get_http
    local_release.get_http = lambda port, path, as_json=True: page.encode("utf-8")
    try:
        return local_release.movement_battles(8000)
    finally:
        local_release.get_http = original


def test_the_controller_counts_only_ready_movement_selectors(playable):
    stationary, _ = playable
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service(stationary, require_authoritative_rules=False))
    with TestClient(app) as client:
        assert _count(client.get("/chat").text) == 0
    # The label an older build gave its silent stationary fallback.
    old = "".join(f'<option value="{i}">B1 — READY</option>' for i in SELECTORS[:5])
    assert _count(old) == 0


def test_a_candidate_that_does_not_serve_all_six_movement_battles_is_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(local_release, "port_free", lambda port: True)
    monkeypatch.setattr(local_release, "wait_for", lambda f, t: True)
    monkeypatch.setattr(local_release.subprocess, "Popen", lambda *a, **kw: SimpleNamespace(poll=lambda: 0))
    body = b'id="build-identity" formatBuildIdentity'
    monkeypatch.setattr(local_release, "get_http", lambda *a: body)
    spec = {"sha": "a" * 40, "version": "0.3.7", "kind": "internal", "source": str(tmp_path), "python": "python",
            "runtime": str(tmp_path / "runtime"), "review": "private.json"}
    with pytest.raises(local_release.Blocked, match="^MOVEMENT_SELECTORS_NOT_READY$"):
        local_release.launch(tmp_path, spec, 8000, None, None)
    assert len(list((tmp_path / "runs").glob("*/stop"))) == 1


def test_a_staged_builds_spatial_reason_reaches_the_operator_and_nothing_else_does(tmp_path):
    import sys

    def run(text):
        code = f"import sys; print({text!r}, file=sys.stderr); sys.exit(2)"
        with pytest.raises(local_release.Blocked) as blocked:
            local_release.command([sys.executable, "-c", code], tmp_path, 30, "PREFLIGHT_FAILED_X")
        return blocked.value
    reason = "SPATIAL_REVIEW_REJECTED movement_reviews.S25"
    seen = run("BLOCKED " + reason + "\n  reason: private words\n  fix: something")
    assert str(seen) == reason and seen.details == (REMEDIES["SPATIAL_REVIEW_REJECTED"],)
    assert str(run("BLOCKED SPATIAL_X secret words here")) == "PREFLIGHT_FAILED_X"
    assert str(run("BLOCKED AUTHORITATIVE_REVIEW_REQUIRED")) == "AUTHORITATIVE_REVIEW_REQUIRED"


def test_a_blocked_restart_leaves_the_running_build_alone_and_explains_itself(monkeypatch, tmp_path, capsys):
    root = tmp_path / "data"
    root.mkdir()
    review = tmp_path / "review.json"
    review.write_text(json.dumps(legacy("LEGACY_REFERENCE_ONLY")), encoding="utf-8")
    spec = {"sha": "a" * 40, "version": "0.3.6", "kind": "internal", "ci_run": "1", "source": str(tmp_path),
            "python": "python", "runtime": str(tmp_path / "runtime"), "review": str(review.resolve()), "driver": "d"}
    state = {"current": {"run": str(tmp_path / "run"), "spec": spec, "port": 8000}, "previous": spec}
    local_release.save_json(root / "current.json", state)
    for name in ("preflight", "activate", "stop_run", "launch"):
        monkeypatch.setattr(local_release, name, lambda *a, **kw: pytest.fail("the running build must not be touched"))
    for action in ("restart", "start", "rollback"):
        assert local_release.main([action, "--root", str(root), "--confirm-idle"]) == 2
        receipt = json.loads(capsys.readouterr().out)
        assert receipt["status"] == "BLOCKED"
        assert receipt["reason"] == "SPATIAL_REVIEWS_MISSING movement_reviews"
        assert any("--migrate" in line for line in receipt["diagnostics"])
    assert local_release.read_json(root / "current.json") == state
