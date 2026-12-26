"""DES-001.7.12.1 — fail-closed first-five B1 admission at trusted bootstrap.

Usage: review_first_five(scenarios, catalogue, reviews=...)
Pass only returned non-None fixtures to create_chat_app(battle_fixtures=...).
Change log: 2026-11-29 DAVOS — explicit per-entry source/scene/rule gates.

The repository manifest is source evidence, never approval. No DB writes,
automatic equipment/scene decisions, runtime SQL, or new rules are introduced.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import json
import re

from aidm.b1_fixtures import B1Candidate, read_candidates
from aidm.battle_registry import BattleFixture, prepare_dice
from aidm.catalogue import (
    CatalogueError, CombatMonsterProfile, MonsterCatalogue, MonsterTestScenarios,
    NotPlayable, TestScenarioDefinition, MonsterSnapshot, build_test_handoff,
)
from aidm.catalogue_combat import prepare_prototype_encounter
from aidm.combat.rules_reference import RuleProfile
from aidm.combat.hit_chart import MonsterHitChart
from aidm.combat.state import EncounterDefinition
from aidm.combat.modifiers import RuleBundle
from aidm.fixture_modifiers import FixtureMeleePlan

_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


@dataclass(frozen=True, slots=True)
class B1MeleeReview:
    """Exact independently reviewed source text and authored ACTION-only scene.

    Reconciles textual B1/Mentzer differences; not a source-stat override.
    BON must verify that all applicable mechanics are supported for this
    specific ordinary, stationary encounter. The reference is matched to
    the stored scene receipt. Nothing here is automatically inferred.
    """
    review_ref: str
    identity: tuple[str, str, str]
    attack_pattern: str
    damage_pattern: str
    save_as: str
    guidance: str = field(repr=False)
    scene: str
    facts: tuple[tuple[str, bool], ...]
    party_roles: tuple[tuple[str, str], ...]
    party_bundles: tuple[RuleBundle, ...] = field(repr=False)

    def matches(self, source: CombatMonsterProfile | MonsterSnapshot) -> bool:
        return (source.identity == self.identity and
                (source.attack_pattern, source.damage_pattern, source.save_as, source.special_attacks_features)
                == (self.attack_pattern, self.damage_pattern, self.save_as, self.guidance))


@dataclass(frozen=True, slots=True)
class B1Review:
    """Trusted host-supplied review record, not an approval inferred from SQL."""
    source_id: str
    revision: int
    record_date: str
    source_review_ref: str
    owner_scene_ref: str
    mechanics_ref: str
    template: EncounterDefinition
    profile: RuleProfile
    mechanics_supported: Callable[[CombatMonsterProfile], bool]
    melee: B1MeleeReview | None = field(default=None, kw_only=True, repr=False)


@dataclass(frozen=True, slots=True)
class ReviewedB1Battle(BattleFixture):
    """Prepared B1 test encounter; explicit provenance, no player approval API."""
    source_id: str
    scenario_code: str
    revision: int
    approval_refs: tuple[str, str, str]
    scenario_name: str = field(kw_only=True)

    def __post_init__(self) -> None:
        self._validate_snapshot()
        if (self.source_id not in ("S12", "S15", "S16", "S20", "S25")
                or self.fixture_id != f"b1.stock.{self.source_id[1:]}"
                or self.scenario_code != f"B1-{self.source_id}"
                or type(self.revision) is not int or self.revision < 1
                or len(self.approval_refs) != 3
                or not all(isinstance(r, str) and _REF.fullmatch(r) for r in self.approval_refs)
                or not self.profile.morale_enabled
                or self.hit_chart is None or not self.hit_chart.approved):
            raise NotPlayable("Invalid reviewed B1 fixture")

    @property
    def status(self) -> str:
        # DES-018.7.4: without reviewed movement this is only the validated source of a battle, never a playable one.
        return "READY" if self.movement_snapshot is not None else "TEST_ONLY"

    @property
    def label(self) -> str:
        # This is a test selector, not a player-facing adventure description.
        # The approved scenario's display name is already loaded from SQL.
        return self.scenario_name


@dataclass(frozen=True, slots=True)
class B1Readiness:
    source_id: str
    fixture_id: str
    blockers: tuple[str, ...]
    fixture: ReviewedB1Battle | None = None

    @property
    def status(self) -> str:
        return "READY" if self.fixture is not None and not self.blockers else "UNSUPPORTED"


def _damage_key(value: str) -> str:
    """Only normalize equivalent 1–N / 1dN notation; never change bonuses."""
    text = value.casefold().strip()
    return re.sub(r"^1[-–]([468])(?=\s|$)", r"1d\1", text)


def _source_matches(candidate: B1Candidate, profile: CombatMonsterProfile,
                    melee: B1MeleeReview | None) -> bool:
    # Numeric B1 facts are never overwritten by a textual reconciliation.
    if not (profile.identity[:2] == ("MentzerBECMI", candidate.species)
            and profile.armor_class == candidate.armor_class
            and profile.hit_dice_text == candidate.hit_dice
            and profile.morale == candidate.morale):
        return False
    if melee is not None:
        # BON's exact, scene-specific source reconciliation, not fuzzy
        # matching or an LLM decision. Must cover attacks/damage/save.
        return melee.matches(profile)
    return (profile.attack_pattern == str(candidate.attacks)
            and _damage_key(profile.damage_pattern) == _damage_key(candidate.damage)
            and profile.save_as == candidate.save_as)


def _row_blockers(candidate: B1Candidate, scenario: TestScenarioDefinition,
                  review: B1Review | None) -> list[str]:
    blockers = []
    if (scenario.code != candidate.scenario_code or scenario.ruleset_code != "MentzerBECMI"
            or scenario.primary_monster_code != candidate.species
            or scenario.origin_reference != candidate.source_ref):
        blockers.append("SOURCE_IDENTITY_MISMATCH")
    if not scenario.ready:
        blockers.append("SCENARIO_OR_CASES_NOT_READY")
    if {(c.case_code, c.phase, c.sequence) for c in scenario.cases} != {
        (f"{candidate.source_id}-SRC", "ENCOUNTER", 1),
        (f"{candidate.source_id}-HANDOFF", "COMBAT_HANDOFF", 2),
        (f"{candidate.source_id}-ROUND", "COMBAT", 3),
    }:
        blockers.append("NORMALIZED_CASE_SET_MISMATCH")
    roster = json.loads(scenario.monster_roster_json)
    expected = candidate.roster()
    # Explicit maximum-count TEST selection from the existing manifest.
    if (scenario.monster_count != candidate.count_max or len(roster) != len(expected)
            or any(not isinstance(actual, dict)
                   or any(actual.get(k) != source[k] for k in
                          ("actor_id", "species", "hp_start", "armor_class", "source_hp_ordinal"))
                   or type(actual.get("hp_start")) is not int
                   for actual, source in zip(roster, expected))):
        blockers.append("SOURCE_ROSTER_MISMATCH")
    if any(not isinstance(a, dict) or not isinstance(a.get("weapon"), str)
           or not a.get("weapon") or a.get("role") not in ("ordinary", "standard")
           for a in roster):
        blockers.append("EQUIPMENT_OR_ROLE_UNRESOLVED")
    if any(not isinstance(a, dict) or not isinstance(a.get("species_record_date"), str)
           or not _DATE.fullmatch(a["species_record_date"])
           or (review is not None and a["species_record_date"] != review.record_date)
           for a in roster):
        blockers.append("SPECIES_VERSION_UNPINNED_OR_STALE")
    count = json.loads(scenario.count_roll_json) if scenario.count_roll_json else None
    if (not isinstance(count, dict)
            or count.get("b1_count_min") != candidate.count_min
            or count.get("b1_count_max") != candidate.count_max
            or count.get("test_selection") != candidate.count_max
            or count.get("selection_policy") != "OWNER_APPROVED_MAXIMUM_TEST_COUNT_NOT_MANDATORY_MODULE_STOCKING"):
        blockers.append("TEST_COUNT_SELECTION_UNAPPROVED")
    scene = json.loads(scenario.scene_facts_json)
    if (scene.get("b1_source_id") != candidate.source_id
            or scene.get("module_page") != candidate.source_page
            or scene.get("stocking_optional") is not True
            or scene.get("actual_room_assignment") is not None
            or scene.get("initial_hostility") != "HOSTILE"
            or scene.get("surprise") != "NONE"
            or scene.get("geometry") != "STATIONARY_MELEE"
            or scene.get("equipment") != "REVIEWED"
            or scene.get("approved_for_test_bootstrap") is not True
            or scene.get("bon_source_approved") is not True
            or scene.get("verified_mechanics") is not True):
        blockers.append("SCENE_OR_SOURCE_APPROVAL_UNRESOLVED")
    if review is not None and (
        scenario.revision != review.revision
        or scene.get("source_review_ref") != review.source_review_ref
        or scene.get("owner_scene_ref") != review.owner_scene_ref
        or scene.get("mechanics_ref") != review.mechanics_ref
    ):
        blockers.append("REVIEW_REVISION_OR_RECEIPT_MISMATCH")
    if review is not None and review.melee is not None:
        m = review.melee
        if (scene.get("melee_review_ref") != m.review_ref
                or scene.get("modifier_environment") != m.scene
                or scene.get("modifier_facts") != dict(m.facts)):
            blockers.append("MELEE_SCENE_OR_RECEIPT_MISMATCH")
    return blockers


def _valid_review(candidate: B1Candidate, review: B1Review) -> bool:
    return (isinstance(review, B1Review) and review.source_id == candidate.source_id
            and type(review.revision) is int and review.revision > 0
            and isinstance(review.record_date, str) and bool(_DATE.fullmatch(review.record_date))
            and all(isinstance(r, str) and _REF.fullmatch(r) for r in
                    (review.source_review_ref, review.owner_scene_ref, review.mechanics_ref))
            and isinstance(review.template, EncounterDefinition)
            and isinstance(review.profile, RuleProfile)
            and review.profile.morale_enabled and review.profile.stationary_fixture
            and review.profile.fixture_loadout_confirmed
            and not review.profile.magic_enabled and not review.profile.missile_enabled
            and callable(review.mechanics_supported)
            and (review.melee is None or (isinstance(review.melee, B1MeleeReview)
                and isinstance(review.melee.review_ref, str) and bool(_REF.fullmatch(review.melee.review_ref))
                and isinstance(review.melee.facts, tuple)
                and isinstance(review.melee.party_bundles, tuple)
                and isinstance(review.melee.party_roles, tuple))))


def _inspect(candidate: B1Candidate, scenarios: MonsterTestScenarios,
             catalogue: MonsterCatalogue, review: B1Review | None,
             hit_chart: MonsterHitChart | None, rules_snapshot_factory=None) -> B1Readiness:
    blockers = []
    if hit_chart is None or not hit_chart.approved:
        blockers.append("APPROVED_HIT_CHART_REQUIRED")
    if review is None:
        blockers.append("EXPLICIT_REVIEW_REQUIRED")
    elif not _valid_review(candidate, review):
        return B1Readiness(candidate.source_id, candidate.fixture_id, ("INVALID_REVIEW",))
    try:
        scenario = scenarios.resolve(candidate.scenario_code, include_unready_test_only=True)
    except CatalogueError:
        blockers.append("SCENARIO_UNAVAILABLE")
        return B1Readiness(candidate.source_id, candidate.fixture_id, tuple(blockers))
    blockers.extend(_row_blockers(candidate, scenario, review))
    # Never use a draft source or resolve an unpinned latest version.
    roster = json.loads(scenario.monster_roster_json)
    dates = {a.get("species_record_date") for a in roster
             if isinstance(a, dict) and isinstance(a.get("species_record_date"), str)}
    source = None
    melee = review.melee if review is not None else None
    if len(dates) == 1 and all(_DATE.fullmatch(d) for d in dates):
        try:
            source = catalogue.resolve("MentzerBECMI", candidate.species, record_date=next(iter(dates)))
            if not source.reference_complete:
                blockers.append("SPECIES_RULES_INCOMPLETE")
            # Capability comes from the actual pinned creature profile and
            # the current rules provider, never an encounter or species ID.
            if hit_chart is not None and not hit_chart.supports(source.hit_dice_text):
                blockers.append("HIT_DICE_BAND_UNIMPLEMENTED")
            # ACTION-only guidance must have an exact reviewed source and
            # scene. Never assume a signed damage bonus is implemented just
            # because a model is connected.
            reviewed_melee = (melee is not None and melee.matches(source)
                              and bool(source.special_attacks_features.strip()))
            if any(re.search(r"\bweapon\s*[+-]\s*\d+", text, re.IGNORECASE)
                   for text in (source.damage_pattern or "", candidate.damage)) and not reviewed_melee:
                blockers.append("WEAPON_DAMAGE_MODIFIER_UNIMPLEMENTED")
            if source.special_attacks_features.strip() and not reviewed_melee:
                blockers.append("SPECIAL_ATTACK_FEATURE_UNIMPLEMENTED")
            if melee is not None and not melee.matches(source):
                blockers.append("MELEE_SOURCE_REVIEW_MISMATCH")
            if (source.movement_turn_feet != candidate.movement_turn_feet
                    or source.movement_round_feet != candidate.movement_round_feet):
                blockers.append("SOURCE_MOVEMENT_OVERRIDE_UNRESOLVED")
        except CatalogueError:
            blockers.append("APPROVED_SPECIES_VERSION_UNAVAILABLE")
    if blockers:
        return B1Readiness(candidate.source_id, candidate.fixture_id, tuple(blockers))
    assert review is not None
    try:
        handoff = build_test_handoff(scenario, catalogue, mechanics_verified_ref=review.mechanics_ref)
        if len(handoff.sources) != 1 or not _source_matches(candidate, handoff.sources[0], melee):
            raise NotPlayable("B1 source override needs explicit implementation")
        definition = prepare_prototype_encounter(
            handoff, authored_template=review.template, mechanics_supported=review.mechanics_supported,
            modifiers_supported=melee.matches if melee is not None else None)
        graph = definition.battleground.spatial_provider()
        # This authored first slice is fully visible stationary melee.
        foes = tuple(a for f in definition.opposing_forces for a in f.side.members)
        if (any(not a.publicly_visible or a.special_action_refs or a.status_tags for a in foes)
                or any(a.status_tags or a.special_action_refs for a in definition.party.members)
                or any(graph.get_relation(a.encounter_actor_id, b.encounter_actor_id).melee_eligible is not True
                       for a in definition.party.members for b in foes)):
            raise NotPlayable("Unimplemented scene or special actor state")
        snapshot = rules_snapshot_factory(definition.members) if rules_snapshot_factory is not None else None
        dice = prepare_dice(definition, review.profile, require_all_ac=True, hit_chart=hit_chart,
                            rules_snapshot=snapshot)
        plan = None
        if melee is not None:
            if source is None or not melee.matches(source):
                raise NotPlayable("Exact approved modifier source unavailable")
            # Build private bundles from the actual pinned source. Encounter
            # roles and circumstances are explicit, not inferred by species.
            monster_rules = tuple(RuleBundle(
                actor.source_ref, source.record_date, source.special_attacks_features,
                (actor.encounter_actor_id,), source_status=source.source_status,
                species=source.monster_name, source_field="SpecialAttacksFeatures")
                for actor in foes)
            party_ids = {a.encounter_actor_id for a in definition.party.members}
            if any(not set(b.actor_ids).issubset(party_ids) for b in melee.party_bundles):
                raise NotPlayable("Party source bound to non-party actor")
            plan = FixtureMeleePlan(
                tuple((a.encounter_actor_id,a.source_ref) for a in definition.members),
                melee.party_roles + tuple((seed.actor_id,seed.role) for seed in handoff.actors),
                melee.facts, melee.scene, melee.party_bundles + monster_rules)
            plan.validate(definition, review.profile.profile_id)
        fixture = ReviewedB1Battle(
            candidate.fixture_id, definition, dice, review.profile, candidate.source_id,
            candidate.scenario_code, review.revision,
            (review.source_review_ref, review.owner_scene_ref, review.mechanics_ref),
            hit_chart=hit_chart, melee_plan=plan, rules_snapshot=snapshot, scenario_name=scenario.name,
            initial_game_seconds={"S12":4500,"S15":7200,"S16":9000,"S20":10800,"S25":12600}[candidate.source_id])
    except (CatalogueError, ValueError):
        return B1Readiness(candidate.source_id, candidate.fixture_id,
                           ("SOURCE_RULE_OR_BOOTSTRAP_UNSUPPORTED",))
    return B1Readiness(candidate.source_id, candidate.fixture_id, (), fixture)


def review_first_five(scenarios: MonsterTestScenarios, catalogue: MonsterCatalogue,
                      *, reviews: Mapping[str, B1Review] | None = None,
                      hit_chart: MonsterHitChart | None = None,
                      rules_snapshot_factory=None) -> tuple[B1Readiness, ...]:
    """Return all five results; one blocked row cannot prevent other inspections.

    No caller-supplied IDs enter SQL. Use explicit review records only. Nothing
    in this function changes readiness, source approval, or database state.
    """
    candidates = read_candidates()
    supplied = reviews or {}
    if set(supplied) - {c.source_id for c in candidates}:
        raise NotPlayable("Unexpected B1 review source ID")
    return tuple(_inspect(c, scenarios, catalogue, supplied.get(c.source_id), hit_chart, rules_snapshot_factory)
                 for c in candidates)
