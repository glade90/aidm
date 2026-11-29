"""First-five B1 source/eligibility regression; all approvals below are MOCKS.

No PEQUOD, no actual owner approval and no B1 UAT is implied by these tests.
"""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.b1_bootstrap import B1Review, review_first_five
from aidm.hit_chart_repository import load_monster_hit_chart
from aidm.test.test_monster_hit_chart import approved_rows
from aidm.b1_fixtures import read_candidates
from aidm.catalogue import MonsterCatalogue, MonsterTestScenarios, NotPlayable
from aidm.combat.dice import FixedRollSource
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.session import CombatSessionService
from aidm.combat.state import ActorPlacement, MeleeEligibility
from aidm.combat.test.test_combat_session import FakeLogger, act
from aidm.config import load_config
from aidm.test.test_catalogue import FakeQuery, case_row, monster_row, scenario_row
from aidm.web.app import create_chat_app

CANDIDATES = read_candidates()
PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True,
                      morale_enabled=True)
RECORD = "2026-11-21"


def rows(candidate, *, reviewed=False):
    roster = candidate.roster()
    if reviewed:
        for entry in roster:
            entry.update(role="ordinary", weapon="shortsword", species_record_date=RECORD)
    scene = {
        "b1_source_id": candidate.source_id, "module_page": candidate.source_page,
        "stocking_optional": True, "actual_room_assignment": None,
        "initial_hostility": "HOSTILE" if reviewed else "UNRESOLVED",
        "surprise": "NONE" if reviewed else "UNRESOLVED",
        "geometry": "STATIONARY_MELEE" if reviewed else "UNRESOLVED",
        "equipment": "REVIEWED" if reviewed else "UNRESOLVED",
        "approved_for_test_bootstrap": reviewed, "bon_source_approved": reviewed,
        "verified_mechanics": reviewed,
        "source_review_ref": "mock.bon", "owner_scene_ref": "mock.owner",
        "mechanics_ref": "mock.rules",
    }
    count = {
        "b1_count_min": candidate.count_min, "b1_count_max": candidate.count_max,
        "test_selection": candidate.count_max,
        "selection_policy": ("OWNER_APPROVED_MAXIMUM_TEST_COUNT_NOT_MANDATORY_MODULE_STOCKING"
                             if reviewed else "PROVISIONAL_MAXIMUM_TEST_COUNT_NOT_MANDATORY_MODULE_STOCKING"),
    }
    row = scenario_row(code=candidate.scenario_code, ready=int(reviewed),
                       status="Ready" if reviewed else "Specified",
                       PrimaryMonsterCode=candidate.species, OriginReference=candidate.source_ref,
                       MonsterCount=candidate.count_max,
                       PartyRosterJson=json.dumps([{"actor_id": a.encounter_actor_id, "hp_start": a.hp_current}
                                                  for a in canonical_three_vs_three().encounter.party.members]),
                       MonsterRosterJson=json.dumps(roster), SceneFactsJson=json.dumps(scene),
                       CountRollJson=json.dumps(count))
    cases = [case_row(code=candidate.scenario_code, status="Ready" if reviewed else "Blocked",
                      number=i, TestCaseCode=f"{candidate.source_id}-{suffix}", TestPhase=phase)
             for i, (suffix, phase) in enumerate(
                 (("SRC", "ENCOUNTER"), ("HANDOFF", "COMBAT_HANDOFF"), ("ROUND", "COMBAT")), 1)]
    source = monster_row(code=candidate.species, record=RECORD, ArmorClass=candidate.armor_class,
                         HitDiceText=candidate.hit_dice, AttackPattern=str(candidate.attacks),
                         DamagePattern=candidate.damage, SaveAs=candidate.save_as,
                         Morale=candidate.morale, SpecialAttacksFeatures="",
                         SpecialEncounterFeatures="")
    return row, cases, source


def review(candidate):
    base = canonical_three_vs_three().encounter
    # Explicit *mock* armour choice for Alho; no real owner approval implied.
    party = replace(base.party, side=replace(base.party.side, members=tuple(
        replace(a, armor_class_source=6) if a.encounter_actor_id == "alho" else a
        for a in base.party.members)))
    force = base.opposing_forces[0]
    prototype = force.side.members[0]
    foes = tuple(replace(prototype, encounter_actor_id=entry["actor_id"],
                         display_name=f"{candidate.species.title()} {i}",
                         hp_current=entry["hp_start"], hp_max=entry["hp_start"])
                 for i, entry in enumerate(candidate.roster(), 1))
    group = replace(force.groups[0], member_actor_ids=tuple(a.encounter_actor_id for a in foes))
    force = replace(force, side=replace(force.side, members=foes), groups=(group,))
    pos = base.battleground.initial_placements[0].position
    area = replace(base.battleground,
                   initial_placements=tuple(ActorPlacement(a.encounter_actor_id, pos)
                                            for a in (*party.members, *foes)),
                   melee_relations=tuple(MeleeEligibility(a.encounter_actor_id, b.encounter_actor_id, True)
                                         for a in party.members for b in foes))
    template = replace(base, party=party, opposing_forces=(force,), battleground=area)
    return B1Review(candidate.source_id, 1, RECORD, "mock.bon", "mock.owner",
                    "mock.rules", template, PROFILE, lambda profile: True)


def inspect(fake, reviews=None, *, approved=True):
    chart = load_monster_hit_chart(lambda *_: approved_rows(), record_date="2026-11-29") if approved else None
    return review_first_five(MonsterTestScenarios(fake), MonsterCatalogue(fake),
                             reviews=reviews, hit_chart=chart)


@pytest.mark.parametrize("candidate", CANDIDATES, ids=lambda c: c.source_id)
def test_each_actual_draft_remains_blocked(candidate):
    row, cases, source = rows(candidate)
    fake = FakeQuery(monsters=[source], scenarios=[row], cases=cases)
    result = next(r for r in inspect(fake) if r.source_id == candidate.source_id)
    assert result.status == "UNSUPPORTED" and result.fixture is None
    assert {"EXPLICIT_REVIEW_REQUIRED", "SCENARIO_OR_CASES_NOT_READY",
            "EQUIPMENT_OR_ROLE_UNRESOLVED", "SPECIES_VERSION_UNPINNED_OR_STALE",
            "SCENE_OR_SOURCE_APPROVAL_UNRESOLVED", "TEST_COUNT_SELECTION_UNAPPROVED"
            }.issubset(result.blockers)
    assert "SOURCE_ROSTER_MISMATCH" not in result.blockers
    assert all("SELECT" in sql.upper() for sql, _ in fake.calls)


@pytest.mark.parametrize("candidate", CANDIDATES, ids=lambda c: c.source_id)
def test_even_mock_review_requires_approved_hit_chart(candidate):
    row, cases, source = rows(candidate, reviewed=True)
    result = next(r for r in inspect(FakeQuery(monsters=[source], scenarios=[row], cases=cases),
                                    {candidate.source_id: review(candidate)}, approved=False)
                  if r.source_id == candidate.source_id)
    assert result.fixture is None and "APPROVED_HIT_CHART_REQUIRED" in result.blockers
    if "weapon +1" in candidate.damage:
        assert "WEAPON_DAMAGE_MODIFIER_UNIMPLEMENTED" in result.blockers


BANDIT = next(c for c in CANDIDATES if c.source_id == "S20")


@pytest.mark.parametrize("fault, expected", [
    ("hp", "SOURCE_ROSTER_MISMATCH"),
    ("pin", "SPECIES_VERSION_UNPINNED_OR_STALE"),
    ("weapon", "EQUIPMENT_OR_ROLE_UNRESOLVED"),
    ("receipt", "REVIEW_REVISION_OR_RECEIPT_MISMATCH"),
    ("count", "TEST_COUNT_SELECTION_UNAPPROVED"),
    ("cases", "NORMALIZED_CASE_SET_MISMATCH"),
    ("special", "SPECIAL_ATTACK_FEATURE_UNIMPLEMENTED"),
    ("weapon_bonus", "WEAPON_DAMAGE_MODIFIER_UNIMPLEMENTED"),
    ("movement", "SOURCE_MOVEMENT_OVERRIDE_UNRESOLVED"),
    ("approval", "APPROVED_SPECIES_VERSION_UNAVAILABLE"),
    ("source_ac", "SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED"),
    ("mechanics", "SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED"),
    ("profile", "INVALID_REVIEW"),
])
def test_bandit_gate_rejects_inconsistent_mock_data(fault, expected):
    row, cases, source = rows(BANDIT, reviewed=True)
    rev = review(BANDIT)
    roster, scene, count = map(json.loads, (row["MonsterRosterJson"], row["SceneFactsJson"], row["CountRollJson"]))
    if fault == "hp": roster[0]["hp_start"] += 1
    elif fault == "pin": roster[0]["species_record_date"] = "2026-11-22"
    elif fault == "weapon": roster[0]["weapon"] = None
    elif fault == "receipt": scene["owner_scene_ref"] = "stale"
    elif fault == "count": count["test_selection"] = 1
    elif fault == "cases": cases[0]["TestCaseCode"] = "WRONG"
    elif fault == "special": source["SpecialAttacksFeatures"] = "Mock unresolved special"
    elif fault == "weapon_bonus": source["DamagePattern"] = "1d6 or by weapon +1"
    elif fault == "movement": source["MovementTurnFeet"] = 120
    elif fault == "approval": source.update(Active=0, SourceStatus="SourceChecked")
    elif fault == "source_ac": source["ArmorClass"] = 5
    elif fault == "mechanics": rev = replace(rev, mechanics_supported=lambda p: False)
    else: rev = replace(rev, profile=replace(PROFILE, morale_enabled=False))
    row.update(MonsterRosterJson=json.dumps(roster), SceneFactsJson=json.dumps(scene),
               CountRollJson=json.dumps(count))
    result = next(r for r in inspect(FakeQuery(monsters=[source], scenarios=[row], cases=cases),
                                    {"S20": rev}) if r.source_id == "S20")
    assert result.fixture is None and expected in result.blockers


def test_mock_reviewed_bandit_admission_uses_existing_selector_and_real_round():
    row, cases, source = rows(BANDIT, reviewed=True)
    fake = FakeQuery(monsters=[source], scenarios=[row], cases=cases)
    results = inspect(fake, {"S20": review(BANDIT)})
    assert len(results) == 5
    assert [r.source_id for r in results if r.status == "READY"] == ["S20"]
    fixture = next(r.fixture for r in results if r.source_id == "S20")
    assert fixture.profile.morale_enabled and fixture.scenario_code == "B1-S20"
    assert [a.hp_current for a in fixture.definition.opposing_forces[0].side.members] == list(BANDIT.source_hp)
    assert fixture.approval_refs == ("mock.bon", "mock.owner", "mock.rules")
    calls = tuple(fake.calls)
    # Deterministic party wins initiative, everyone misses, next round begins.
    faces = (6, 2, 1, 1, 1, 1, 1, 1, 6, 2)
    service = CombatSessionService(battle_fixtures=(fixture,), roll_source_factory=lambda: FixedRollSource(faces))
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service)
    with TestClient(app) as client:
        html = client.get("/chat").text
        assert html.count('value="b1.stock.20"') == 1
        assert '<option value="b1.stock.20">B1 S20 — reviewed stock test — READY</option>' in html
        assert '<option value="b1.stock.12" disabled>' in html
        assert "mock.bon" not in html and "B1-S20" not in html
        def request(kind, fid, **extra):
            return client.post("/api/turn", json={"session_id":"s1",
                "combat":{"kind":kind, "fixture_id":fid, **extra}}).json()
        assert request("START", "b1.stock.12")["status"] == "BLOCKED"
        start = request("START", fixture.fixture_id)["combat"]
        assert start["fixture_status"] == "READY"
        assert "Morale deliberately disabled in scenario" not in start["deferred_labels"]
        assert len(start["next_decision"]["allowed_targets"]) == 4
        after = act(client, start, "Bandit 1", action_id="b1-mock-attack")
        assert after["status"] == "NEEDS_PLAYER_INPUT"
        last = act(client, after["combat"], "HOLD", action_id="b1-mock-round")
        assert last["status"] == "NEEDS_PLAYER_INPUT"
        assert last["combat"]["current_round"] == 2
        engine = service._sessions["s1"].engine
        assert any(e.kind == "MELEE_RESOLVED" for e in engine.journal())
        assert any(e.kind == "ROUND_COMPLETED" for e in engine.journal())
        reset = request("RESET", fixture.fixture_id, encounter_id=start["encounter_id"])["combat"]
        assert reset["encounter_id"] != start["encounter_id"]
        assert act(client, start, "HOLD", action_id="stale")["status"] == "BLOCKED"
        assert tuple(fake.calls) == calls


def test_unrecognized_review_is_rejected_before_provider_access():
    fake = FakeQuery()
    with pytest.raises(NotPlayable):
        inspect(fake, {"S99": review(BANDIT)})
    assert not fake.calls
