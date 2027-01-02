"""DES-001.7.1 trusted bootstrap for additional TEST_ONLY battles.

Usage: prepare_test_battle(scenarios, catalogue, scenario_code=..., ...)
Pass the returned immutable snapshot to CombatSessionService(battle_fixtures=...).
Change Log: 2026-11-29 DAVOS — explicit read-only catalogue selection boundary.

No SQL in Combat, browser, or reset; no B1 approvals or new combat mechanics.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import re

from aidm.catalogue import (
    CombatMonsterProfile, MonsterCatalogue, MonsterTestScenarios, NotPlayable,
    build_test_handoff,
)
from aidm.catalogue_combat import prepare_prototype_encounter
from aidm.fixture_modifiers import FixtureMeleePlan
from aidm.combat.dice import Die
from aidm.combat.hit_chart import MonsterHitChart
from aidm.combat.engine import DiceKit
from aidm.combat.rules_reference import PrototypeReferenceProvider, RuleProfile, UnsupportedRule, resolve_wielded_weapon
from aidm.combat.state import EncounterDefinition

_TEST_ID = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,79}\Z")


@dataclass(frozen=True, slots=True)
class BattleFixture:
    """Trusted process-local, source-pinned TEST_ONLY selection; never client input."""

    fixture_id: str
    definition: EncounterDefinition
    dice: DiceKit
    profile: RuleProfile
    initial_game_seconds: int = field(default=4500, kw_only=True)
    hit_chart: MonsterHitChart | None = field(default=None, kw_only=True)
    melee_plan: FixtureMeleePlan | None = field(default=None, kw_only=True, repr=False)
    rules_snapshot: object | None = field(default=None, kw_only=True, repr=False)
    movement_snapshot: object | None = field(default=None, kw_only=True, repr=False)
    reviewed_missile_scene: object | None = field(default=None, kw_only=True, repr=False)
    lighting: object | None = field(default=None, kw_only=True, repr=False)
    # DES-018.2.3 lighting lab only: a trusted callable (definition) -> (round -> movement grants) for a synthetic
    # fixture that must be movement-capable without a service-wide synthetic-movement factory.
    movement_allowances: object | None = field(default=None, kw_only=True, repr=False)
    # Test preparations only: authored arrows for a synthetic fixture (a reviewed battle uses reviewed_missile_scene).
    missile_scene: object | None = field(default=None, kw_only=True, repr=False)
    # Test preparations only: whether the fallen are in the way (a reviewed battle takes this from its own rules profile).
    dead_occupancy: object | None = field(default=None, kw_only=True, repr=False)
    # DES-001.4.2: the casters, spells and creature facts of this battle (aidm.combat.casting.CastingSetup), if it has any.
    casting: object | None = field(default=None, kw_only=True, repr=False)
    # Test battles only: where casting is active, the caster begins with so many different spells, drawn at random from those
    # that can be cast, in place of the ones his review names (DES-001.7.1.2).
    spells_at_random: int = field(default=0, kw_only=True)
    # Optional safe selector text (a trusted fixture title, never source data); the default label is unchanged.
    display_label: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if (not isinstance(self.fixture_id, str) or not _TEST_ID.fullmatch(self.fixture_id)
                or self.fixture_id.casefold().startswith("b1")
                or self.fixture_id == "owner-canonical-3v3-fixture-v1"):
            raise NotPlayable("Unsupported additional test fixture ID")
        self._validate_snapshot()

    def _validate_snapshot(self) -> None:
        if type(self.initial_game_seconds) is not int or self.initial_game_seconds <= 0:
            raise NotPlayable("Positive test fixture initial game time required")
        if (not isinstance(self.definition, EncounterDefinition)
                or not isinstance(self.dice, DiceKit)
                or not isinstance(self.profile, RuleProfile)
                or (self.hit_chart is not None and not isinstance(self.hit_chart, MonsterHitChart))):
            raise NotPlayable("Complete trusted battle snapshot required")
        if self.rules_snapshot is not None:
            from aidm.combat.pequod_rules import CombatRulesSnapshot
            if not isinstance(self.rules_snapshot, CombatRulesSnapshot) or self.rules_snapshot.hit_chart != self.hit_chart:
                raise NotPlayable("Invalid authoritative rules snapshot")
            self.rules_snapshot.validate_encounter(self.definition.members, self.profile, self.dice)
        from aidm.computed_geometry import REVIEWED_PROVENANCE
        graph=self.definition.battleground.spatial_snapshot
        reviewed=graph is not None and graph.provenance==REVIEWED_PROVENANCE
        if reviewed or self.movement_snapshot is not None:
            from aidm.reviewed_movement import ReviewedMovementSnapshot
            if not reviewed or not isinstance(self.movement_snapshot,ReviewedMovementSnapshot):
                raise NotPlayable("Reviewed movement requires complete typed authority")
            self.movement_snapshot.validate(self.definition,self.profile,self.rules_snapshot)
        if self.reviewed_missile_scene is not None or (reviewed and self.profile.missile_enabled):
            from aidm.combat.missile import MissileScene
            if not reviewed or not self.profile.missile_enabled or not isinstance(self.reviewed_missile_scene,MissileScene):
                raise NotPlayable("Explicit reviewed missile loadout required")
            from aidm.combat.missile import missile_intent
            from aidm.combat.state import Origin
            by_actor={a.encounter_actor_id:a for a in self.definition.members}
            if (not self.reviewed_missile_scene.ammunition or self.reviewed_missile_scene.cover
                    or not self.definition.battleground.computed_scene.open_space_no_cover
                    or any(a not in by_actor or by_actor[a].origin is not Origin.CHARACTER
                           or n<=0 for a,w,n in self.reviewed_missile_scene.ammunition)):
                raise NotPlayable("Only reviewed ordinary character shots in open space supported")
            for a,w,n in self.reviewed_missile_scene.ammunition:
                missile_intent(self.rules_snapshot,by_actor[a],self.profile,w)
        if self.missile_scene is not None:
            from aidm.combat.missile import MissileScene
            if reviewed or not isinstance(self.missile_scene, MissileScene) or self.movement_allowances is None:
                raise NotPlayable("Authored arrows belong to a synthetic movement-capable fixture")
        if type(self.spells_at_random) is not int or self.spells_at_random < 0:
            raise NotPlayable("Invalid number of spells to draw")
        if self.casting is not None:
            from aidm.combat.casting import CastingSetup
            if (not isinstance(self.casting, CastingSetup) or self.definition.battleground.computed_scene is None
                    or {a for a, _ in self.casting.kind_of} != {a.encounter_actor_id for a in self.definition.members}):
                raise NotPlayable("Casting requires its complete setup on computed geometry")
        if self.lighting is not None:
            # DES-018.2.3: a reviewed lighting scene needs computed spatial facts and names only roster actors.
            from aidm.illumination.runtime import LightingSetup
            roster = {a.encounter_actor_id for a in self.definition.members}
            if (not isinstance(self.lighting, LightingSetup)
                    or self.definition.battleground.computed_scene is None
                    or {f.actor_id for f in self.lighting.scene.actors} != roster):
                raise NotPlayable("Valid reviewed lighting scene on computed geometry required")
        if self.display_label is not None and (not isinstance(self.display_label, str)
                                               or not 0 < len(self.display_label) <= 120):
            raise NotPlayable("Invalid fixture display label")
        if self.movement_allowances is not None and (not callable(self.movement_allowances)
                                                     or self.movement_snapshot is not None):
            raise NotPlayable("Lab movement allowances must be a trusted callable on a synthetic fixture")
        if self.melee_plan is not None:
            if not isinstance(self.melee_plan, FixtureMeleePlan):
                raise NotPlayable("Invalid trusted melee plan")
            self.melee_plan.validate(self.definition, self.profile.profile_id)

    @property
    def status(self) -> str:
        return "READY" if self.movement_snapshot is not None else "TEST_ONLY"

    @property
    def label(self) -> str:
        """Do not project DB descriptions, origins, hidden HP or source details."""
        if self.display_label:
            return self.display_label
        return (f"Reviewed DB-backed movement test {self.fixture_id}" if self.movement_snapshot is not None
                else f"Source-pinned synthetic test {self.fixture_id}")


def prepare_test_battle(
    scenarios: MonsterTestScenarios,
    catalogue: MonsterCatalogue,
    *,
    scenario_code: str,
    authored_template: EncounterDefinition,
    profile: RuleProfile,
    mechanics_verified_ref: str,
    mechanics_supported: Callable[[CombatMonsterProfile], bool],
    hit_chart: MonsterHitChart | None = None,
    initial_game_seconds: int = 4500,
) -> BattleFixture:
    """Resolve approved rows once, validate the existing rule subset and pin dice.

    Call from trusted Meta/test bootstrap, not on player START or RESET.
    Only stationary melee TEST_ONLY scenarios are admitted in this increment;
    authentic B1 activation requires DES-001.7.12.1 and independent approval.
    """
    if (not isinstance(scenario_code, str) or not _TEST_ID.fullmatch(scenario_code)
            or scenario_code.casefold().startswith("b1")):
        raise NotPlayable("Additional B1 or invalid test scenario not eligible")
    if (not isinstance(profile, RuleProfile) or not profile.fixture_loadout_confirmed
            or not profile.stationary_fixture or profile.magic_enabled or profile.missile_enabled):
        raise NotPlayable("Verified stationary test loadout and supported rules required")
    scenario = scenarios.resolve(scenario_code)
    handoff = build_test_handoff(scenario, catalogue,
                                 mechanics_verified_ref=mechanics_verified_ref)
    definition = prepare_prototype_encounter(
        handoff, authored_template=authored_template,
        mechanics_supported=mechanics_supported,
    )
    return BattleFixture(scenario_code, definition, prepare_dice(definition, profile, hit_chart=hit_chart),
                         profile, hit_chart=hit_chart, initial_game_seconds=initial_game_seconds)


def prepare_dice(definition: EncounterDefinition, profile: RuleProfile, *,
                 require_all_ac: bool = False,
                 hit_chart: MonsterHitChart | None = None, rules_snapshot=None) -> DiceKit:
    """Preflight using the actual engine provider, not a second rules table."""
    rules = rules_snapshot if rules_snapshot is not None else PrototypeReferenceProvider(hit_chart)
    attack, damage = {}, {}
    try:
        for actor in definition.members:
            ident = actor.encounter_actor_id
            if not actor.equipped_items:
                raise UnsupportedRule("Missing authored weapon")
            weapon = resolve_wielded_weapon(rules, actor, profile)
            rules.attack_target(actor, 9)
            if require_all_ac:
                ac, _ = rules.effective_ac(actor, profile)
                for attacker in definition.members:
                    if attacker.side_id != actor.side_id:
                        rules.attack_target(attacker, ac)
            rules.strength_modifier(actor, "MELEE_TO_HIT")
            rules.strength_modifier(actor, "MELEE_DAMAGE")
            attack[ident] = Die(f"fixture-{ident}-attack-d20", 20, "gold")
            damage[ident] = Die(f"fixture-{ident}-damage-d{weapon.sides}", weapon.sides, "red")
    except UnsupportedRule:
        raise NotPlayable("Prepared encounter exceeds current combat rule subset") from None
    initiative = {s.side_id: Die(f"fixture-{s.side_id}-initiative-d6", 6, "white")
                  for s in definition.sides}
    return DiceKit(initiative, attack, damage,
                   morale=(Die("fixture-morale-A-d6", 6, "white"),
                           Die("fixture-morale-B-d6", 6, "black")))
