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
                       ScenarioName=f"B1 {candidate.source_id} — {candidate.count_max} {candidate.label}",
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
    graph = fixture.definition.battleground.spatial_provider()
    assert len(graph.snapshot().nodes) == len(fixture.definition.members)
    assert all(graph.get_relation(a.encounter_actor_id, b.encounter_actor_id).melee_eligible
               for a in fixture.definition.party.members
               for b in fixture.definition.opposing_forces[0].side.members)
    calls = tuple(fake.calls)
    # Deterministic party wins initiative, everyone misses, next round begins.
    faces = (6, 2, 1, 1, 1, 1, 1, 1, 6, 2)
    service = CombatSessionService(battle_fixtures=(fixture,), roll_source_factory=lambda: FixedRollSource(faces))
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service)
    with TestClient(app) as client:
        html = client.get("/chat").text
        assert html.count('value="b1.stock.20"') == 1
        assert '<option value="b1.stock.20">B1 S20 — 4 Bandits — TEST_ONLY</option>' in html
        assert '<option value="b1.stock.12" disabled>' in html
        assert "mock.bon" not in html and "B1-S20" not in html
        def request(kind, fid, **extra):
            return client.post("/api/turn", json={"session_id":"s1",
                "combat":{"kind":kind, "fixture_id":fid, **extra}}).json()
        assert request("START", "b1.stock.12")["status"] == "BLOCKED"
        start = request("START", fixture.fixture_id)["combat"]
        assert start["fixture_status"] == "TEST_ONLY"
        assert start["clock"] == {"elapsed_game_seconds":10800,"encounter_initial_game_seconds":10800,
                                  "completed_combat_rounds":0,"clock_version":0}
        assert "Morale deliberately disabled in scenario" not in start["deferred_labels"]
        assert len(start["next_decision"]["allowed_targets"]) == 4
        after = act(client, start, "Bandit 1", action_id="b1-mock-attack")
        assert after["status"] == "NEEDS_PLAYER_INPUT"
        last = act(client, after["combat"], "HOLD", action_id="b1-mock-round")
        assert last["status"] == "NEEDS_PLAYER_INPUT"
        assert last["combat"]["current_round"] == 2
        assert last["combat"]["clock"]["elapsed_game_seconds"] == 10810
        assert last["combat"]["clock"]["completed_combat_rounds"] == 1
        engine = service._sessions["s1"].engine
        assert engine.spatial_provider.snapshot() == graph.snapshot()
        assert any(e.kind == "MELEE_RESOLVED" for e in engine.journal())
        assert any(e.kind == "ROUND_COMPLETED" for e in engine.journal())
        reset = request("RESET", fixture.fixture_id, encounter_id=start["encounter_id"])["combat"]
        assert reset["encounter_id"] != start["encounter_id"]
        assert reset["clock"] == start["clock"]
        assert act(client, start, "HOLD", action_id="stale")["status"] == "BLOCKED"
        assert tuple(fake.calls) == calls


def test_unrecognized_review_is_rejected_before_provider_access():
    fake = FakeQuery()
    with pytest.raises(NotPlayable):
        inspect(fake, {"S99": review(BANDIT)})
    assert not fake.calls


# These are deliberately MOCK approved versions with source-faithful B1
# counts/HP, and independently authored example melee review data. Neither
# the real source versions nor real scene approvals are asserted by CI.
def reviewed_melee(candidate):
    from aidm.b1_bootstrap import B1MeleeReview
    from aidm.combat.modifiers import RuleBundle
    row, cases, source = rows(candidate, reviewed=True)
    review0 = review(candidate)
    if candidate.source_id == "S12":
        source.update(AttackPattern="1 weapon", DamagePattern="By weapon + 1",
                      SaveAs="Fighter 2",
                      SpecialAttacksFeatures="One equipped weapon attack. Add +1 to weapon DAMAGE only on a hit.")
    else:
        source.update(AttackPattern="1 attack using an actually equipped weapon",
                      DamagePattern="By equipped weapon; no innate bonus",
                      SaveAs="Normal Man",
                      SpecialAttacksFeatures="Ordinary creature takes -1 to HIT in full daylight, not in torchlight.")
    ids = tuple(a.encounter_actor_id for a in review0.template.party.members)
    melee = B1MeleeReview(
        "mock.melee." + candidate.source_id, ("MentzerBECMI", candidate.species, RECORD),
        source["AttackPattern"], source["DamagePattern"], source["SaveAs"], source["SpecialAttacksFeatures"],
        "Reviewed mock underground torchlit stationary melee; no daylight or special roles.",
        (("FULL_DAYLIGHT", False),), tuple((i, "party character") for i in ids),
        (RuleBundle("mock.party.loadout", "mock-v1",
                    "No additional special modifiers beyond the deterministic rules for this mock loadout.",
                    ids),))
    scene = json.loads(row["SceneFactsJson"])
    scene.update(melee_review_ref=melee.review_ref, modifier_environment=melee.scene,
                 modifier_facts=dict(melee.facts))
    row["SceneFactsJson"] = json.dumps(scene)
    return row, cases, source, replace(review0, melee=melee)


@pytest.mark.parametrize("fault,expected", [
    ("source", "MELEE_SOURCE_REVIEW_MISMATCH"),
    ("scene", "MELEE_SCENE_OR_RECEIPT_MISMATCH"),
    ("receipt", "MELEE_SCENE_OR_RECEIPT_MISMATCH"),
    ("party", "SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED"),
    ("mechanics", "SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED"),
    ("numeric", "SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED"),
])
def test_reviewed_melee_cannot_bypass_exact_source_and_scene_gates(fault, expected):
    candidate = next(c for c in CANDIDATES if c.source_id == "S25")
    row, cases, source, rev = reviewed_melee(candidate)
    scene = json.loads(row["SceneFactsJson"])
    if fault == "source": source["SpecialAttacksFeatures"] += " Changed."
    elif fault == "scene": scene["modifier_facts"] = {"FULL_DAYLIGHT": True}
    elif fault == "receipt": scene["melee_review_ref"] = "other"
    elif fault == "party": rev = replace(rev, melee=replace(rev.melee, party_bundles=()))
    elif fault == "mechanics": rev = replace(rev, mechanics_supported=lambda _: False)
    else: source["ArmorClass"] = 5
    row["SceneFactsJson"] = json.dumps(scene)
    result = next(r for r in inspect(FakeQuery(monsters=[source], scenarios=[row], cases=cases),
                                    {candidate.source_id:rev}) if r.source_id==candidate.source_id)
    assert result.fixture is None and expected in result.blockers


def test_two_b1_mock_reviewed_battles_use_selected_private_modifier_source_and_reset():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.modifiers import ModelModifierAgent
    from aidm.test.test_battle_registry import turn
    choices = [next(c for c in CANDIDATES if c.source_id == ident) for ident in ("S12","S25")]
    authored = [reviewed_melee(c) for c in choices]
    fake = FakeQuery(monsters=[x[2] for x in authored], scenarios=[x[0] for x in authored],
                     cases=[case for x in authored for case in x[1]])
    results = inspect(fake, {x[3].source_id:x[3] for x in authored})
    assert [r.source_id for r in results if r.status=="READY"] == ["S12","S25"]
    fixtures = tuple(r.fixture for r in results if r.fixture is not None)
    for fixture, candidate in zip(fixtures,choices,strict=True):
        assert [a.hp_current for a in fixture.definition.opposing_forces[0].side.members] == list(candidate.source_hp)
        assert fixture.melee_plan is not None
        graph = fixture.definition.battleground.spatial_provider()
        assert len(graph.snapshot().nodes) == len(fixture.definition.members)
        assert all(graph.get_relation(a.encounter_actor_id, b.encounter_actor_id).melee_eligible
                   for a in fixture.definition.party.members
                   for b in fixture.definition.opposing_forces[0].side.members)
    with pytest.raises(ValueError,match="explicit modifier interpreter"):
        CombatSessionService(battle_fixtures=fixtures)
    with pytest.raises(ValueError,match="explicit modifier interpreter"):
        create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),battle_fixtures=fixtures)

    # Fake transport exercises COSTA's real v4 parser/resolver; the test
    # oracle deliberately chooses the expected response from supplied text.
    captured=[]
    def transport(body,key,timeout):
        request=json.loads(body)
        ctx=json.loads(request["input"])
        captured.append(ctx)
        rules=ctx["authoritative_rules"]
        effect=[]
        if "+1 to weapon DAMAGE" in rules[0]["rules"]:
            effect=[{"amount":1,"source_id":rules[0]["source_id"],
                     "reason":"Mock source weapon damage bonus","duration":"ACTION"}]
        response={"status":"OK","reason":"","hit_modifiers":[],"damage_modifiers":effect}
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(response)}]}]}
    policy=ModelModifierAgent.from_live_policy(
        OpenAIResponsesPolicy(api_key="fake",model="fixture",transport=transport),max_attempts=1)
    # Opponents act first, first one hits and rolls 1 damage, others miss.
    faces=(1,6,20,1,*([1]*30))
    calls=tuple(fake.calls)
    service=CombatSessionService(battle_fixtures=fixtures,fixture_modifier_policy=policy,
                                 roll_source_factory=lambda:FixedRollSource(faces))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        html=client.get("/chat").text
        assert '<option value="b1.stock.12">' in html and '<option value="b1.stock.25">' in html
        assert "One equipped weapon attack" not in html and "mock.melee" not in html
        start=turn(client,fixtures[0].fixture_id)["combat"]
        assert start["fixture_status"]=="TEST_ONLY"
        assert start["clock"]["elapsed_game_seconds"]==4500
        eng=service._sessions["s1"].engine
        attacks=[e.details for e in eng.journal() if e.kind=="MELEE_RESOLVED"]
        assert len(attacks)==4 and attacks[0]["needed_hit"]==12
        assert attacks[0]["modifier_interpretation"]["contract"]=="melee-v4"
        assert attacks[0]["modifier_interpretation"]["special_damage"]==1
        assert attacks[0]["damage"]==2
        assert eng.snapshot()["hp"]["alho"]==6
        assert len(captured)==4 and all(c["attacker"]["role"]=="ordinary" for c in captured)
        assert all(c["circumstances"]["facts"]=={"FULL_DAYLIGHT":False} for c in captured)
        assert all(c["authoritative_rules"][0]["source_id"]=="Rules.Monster:MentzerBECMI:GNOLL:"+RECORD for c in captured)
        # A player attack also uses the same resolver, but its own reviewed
        # rule bundle, never the previous creature's source.
        after=act(client,start,choices[0].species.title()+" 1",action_id="mock-pc")
        assert after["status"]=="NEEDS_PLAYER_INPUT"
        assert any(c["authoritative_rules"][0]["source_id"]=="mock.party.loadout" for c in captured[4:])
        mark=len(captured)
        other=turn(client,fixtures[1].fixture_id,old=start["encounter_id"])["combat"]
        assert other["encounter_id"]!=start["encounter_id"]
        assert other["clock"]["elapsed_game_seconds"]==12600
        assert other["clock"]["completed_combat_rounds"]==0
        eng2=service._sessions["s1"].engine
        attacks=[e.details for e in eng2.journal() if e.kind=="MELEE_RESOLVED"]
        assert len(attacks)==6 and attacks[0]["needed_hit"]==13
        assert attacks[0]["modifier_interpretation"]["special_damage"]==0
        assert eng2.snapshot()["hp"]["alho"]==7
        assert len(captured)-mark==6
        assert all(c["authoritative_rules"][0]["source_id"]=="Rules.Monster:MentzerBECMI:GOBLIN:"+RECORD for c in captured[mark:])
        assert act(client,start,"HOLD",action_id="stale-context")["status"]=="BLOCKED"
        assert tuple(fake.calls)==calls


def test_live_fixture_factory_requires_explicit_policy_when_no_live_configuration():
    # The app must not make a live call merely because a reviewed fixture
    # carries private source guidance. Offline callers inject the model.
    candidate=next(c for c in CANDIDATES if c.source_id=="S25")
    row,cases,source,rev=reviewed_melee(candidate)
    fixture=next(r.fixture for r in inspect(FakeQuery(monsters=[source],scenarios=[row],cases=cases),
                                             {candidate.source_id:rev}) if r.source_id==candidate.source_id)
    assert fixture is not None and fixture.melee_plan is not None
    with pytest.raises(ValueError,match="explicit modifier interpreter"):
        create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),battle_fixtures=(fixture,))
