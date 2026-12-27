"""DES-001.6.4 shared immutable combat reference provider candidate.

All mechanical values come from explicit pinned snapshots; no runtime SQL or
prototype fallback. The existing engine consumes the ReferenceProvider seam.
Activation remains a separately reviewed bootstrap step.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from aidm.catalogue import CatalogueError
from aidm.combat_reference_repository import AbilityHitSnapshot, ClassLevelKey
from aidm.equipment_reference_repository import EquipmentSnapshot, die_sides
from aidm.rule_profiles import RuleProfileSnapshot
from .hit_chart import MonsterHitChart, HitChartError
from .rules_reference import (
    WeaponRule, ModifierContribution, RuleProfile, UnsupportedRule, class_level_parts, effective_ability_score)
from .state import Origin


def _actor_class(actor, version):
    _race, klass, level = class_level_parts(actor.class_level_ref)
    try:
        return ClassLevelKey(version, klass, level)
    except (CatalogueError, ValueError):
        raise UnsupportedRule("Unsupported class-level identity") from None


@dataclass(frozen=True, slots=True)
class CombatRulesSnapshot:
    equipment: EquipmentSnapshot
    ability_hit: AbilityHitSnapshot
    profile: RuleProfileSnapshot
    hit_chart: MonsterHitChart
    class_level_record_date: str

    def __post_init__(self):
        if (not isinstance(self.equipment, EquipmentSnapshot)
                or not isinstance(self.ability_hit, AbilityHitSnapshot)
                or not isinstance(self.profile, RuleProfileSnapshot)
                or not isinstance(self.hit_chart, MonsterHitChart) or not self.hit_chart.approved
                or self.equipment.record_date != self.ability_hit.record_date
                or any(k.record_date != self.class_level_record_date
                       for k, _ in self.ability_hit.character_hits)):
            raise UnsupportedRule("Inconsistent authoritative combat reference versions")

    @property
    def identity(self):
        return (self.profile.ruleset, self.profile.profile_code, self.profile.revision,
                self.equipment.record_date, self.class_level_record_date, self.hit_chart.record_date)

    def _equipment(self, alias):
        try:
            return self.equipment.definition(alias)
        except CatalogueError as exc:
            raise UnsupportedRule(str(exc)) from None

    def _check_profile(self, profile):
        if not isinstance(profile, RuleProfile) or profile.damage_mode != self.profile.damage_mode:
            raise UnsupportedRule("Combat profile differs from pinned reference profile")
        if not set(profile.house_rule_overlays).issubset({d.legacy_ref for d in self.profile.decisions}):
            raise UnsupportedRule("Combat profile requests unselected overlay")

    def weapon(self, weapon_id, profile):
        self._check_profile(profile)
        row = self._equipment(weapon_id)
        if row.category != "WEAPON":
            raise UnsupportedRule("Selected equipment cannot attack")
        damage = row.attack_damage
        rule_id, version, origin, source = row.code, row.record_date, "BASE_RULES", row.source
        try:
            if row.required_decision is not None:
                decision = self.profile.require(*row.required_decision)
                if ((decision.target, decision.property_code, decision.kind) !=
                        (row.code, "ADDED_WEAPON", "HOUSE_RULE")
                        or decision.legacy_ref not in profile.house_rule_overlays):
                    raise UnsupportedRule("Weapon overlay not selected")
                value = decision.selected_value
                if value.get("allowed") is not True:
                    raise UnsupportedRule("Weapon is not permitted by selected decision")
                damage = value["attack_damage"]
                rule_id, version, origin, source = (decision.legacy_ref, decision.revision,
                    "OWNER_APPROVED_HOUSE_RULE", decision.source_reference)
            elif self.profile.damage_mode == "STANDARD_DAMAGE":
                damage = self.equipment.parameters.standard_damage
                rule_id, source = "STANDARD_DAMAGE", self.equipment.parameters.source
            sides = die_sides(damage)
        except CatalogueError as exc:
            raise UnsupportedRule(str(exc)) from None
        mode = "both" if row.melee and row.missile else "melee" if row.melee else "missile"
        return WeaponRule(row.alias, sides, rule_id, version, origin, row.hands,
                          row.shield_compatible, row.classes or None, mode, source)

    def _modifier(self, actor, operation, ability):
        if actor.origin is Origin.CREATURE:
            return ModifierContribution(actor.source_ref, operation, 0, "MONSTER_NO_CHARACTER_" + ability)
        score, source = effective_ability_score(actor, ability)
        try:
            value = self.ability_hit.ability(operation, score)
        except CatalogueError as exc:
            raise UnsupportedRule(str(exc)) from None
        return ModifierContribution(source, operation, value.amount,
                                    f"AbilityModifier:{value.record_date}:{operation}")

    def strength_modifier(self, actor, operation):
        if operation not in ("MELEE_TO_HIT", "MELEE_DAMAGE"):
            raise UnsupportedRule("Unsupported Strength operation")
        return self._modifier(actor, operation, "STR")

    def missile_modifier(self, actor):
        return self._modifier(actor, "MISSILE_TO_HIT", "DEX")

    def is_shield(self, alias):
        return self._equipment(alias).category == "SHIELD"

    def effective_ac(self, defender, profile):
        self._check_profile(profile)
        # Supplied final AC is authoritative, including creature AC. Never add DEX twice.
        if defender.armor_class_source is not None:
            return defender.armor_class_source, (ModifierContribution(
                defender.source_ref, "ARMOR_CLASS", 0, "OWNER_SOURCE_AC"),)
        if defender.origin is Origin.CREATURE or not profile.fixture_loadout_confirmed:
            raise UnsupportedRule("Derived armour requires verified character loadout")
        rows = [self._equipment(i.item_ref) for i in defender.equipped_items]
        armour = [r for r in rows if r.category == "ARMOUR"]
        shields = [r for r in rows if r.category == "SHIELD"]
        if len(shields) > 1 or len(armour) != (0 if defender.unarmoured_base_ac is not None else 1):
            raise UnsupportedRule("Missing or ambiguous base armour/shield")
        if armour:
            base = armour[0]
            entries = [ModifierContribution(base.alias, "ARMOR_CLASS", base.base_ac,
                                           f"EquipmentDefinition:{base.record_date}:{base.code}")]
        else:
            entries = [ModifierContribution("no armour", "ARMOR_CLASS", defender.unarmoured_base_ac,
                                            defender.source_ref + ":BaseAC")]
        if shields:
            shield = shields[0]
            entries.append(ModifierContribution(shield.alias, "ARMOR_CLASS",
                           shield.shield_adjustment, f"EquipmentDefinition:{shield.record_date}:{shield.code}"))
            if shield.magic_adjustment:
                entries.append(ModifierContribution(shield.alias, "ARMOR_CLASS",
                               shield.magic_adjustment, f"EquipmentDefinition:{shield.record_date}:{shield.code}:MAGIC"))
        # DES-001.6.4.1: sign is reversed for descending AC.
        dex = self._modifier(defender, "ARMOR_CLASS", "DEX")
        entries.append(ModifierContribution(dex.source_id, dex.operation, -dex.amount, dex.rule_id))
        return sum(e.amount for e in entries), tuple(entries)

    def attack_target(self, actor, defender_ac):
        if actor.origin is Origin.CREATURE:
            try:
                return self.hit_chart.lookup(actor.monster_hd_ref, defender_ac)
            except HitChartError as exc:
                raise UnsupportedRule(str(exc)) from None
        try:
            value = self.ability_hit.character_hit(
                _actor_class(actor, self.class_level_record_date), defender_ac)
        except CatalogueError as exc:
            raise UnsupportedRule(str(exc)) from None
        return value.amount, f"CharacterHitRoll:{value.record_date}:{actor.class_level_ref}"

    def supports_monster_hit_dice(self, hit_dice):
        return self.hit_chart.supports(hit_dice)

    def missile_range(self, weapon_ref, distance, *, target_immobile):
        row = self._equipment(weapon_ref)
        if (not row.missile or type(distance) not in (int, float)
                or not isfinite(distance) or distance < 0 or type(target_immobile) is not bool):
            raise UnsupportedRule("Invalid missile facts")
        p = self.equipment.parameters
        if row.missile_type == "THROWN":
            if distance < p.thrown_minimum_ft:
                raise UnsupportedRule("Target too close for thrown weapon")
        else:
            # Existing selected HR-005 policy, not a literal weapon identity.
            decisions = self.profile.selected("MISSILE_DEVICE_SHOT", "DEVICE_CLOSE_RANGE")
            if len(decisions) != 1:
                raise UnsupportedRule("Selected close-range device policy required")
            policy = decisions[0].selected_value
            if distance < policy["minimum_ft"] and not (target_immobile and policy["immobile_exception"]):
                raise UnsupportedRule("Target too close for missile device")
        short, medium, long = row.ranges
        if distance > long:
            raise UnsupportedRule("Missile target outside range")
        i = 0 if distance <= short else 1 if distance <= medium else 2
        return ("SHORT", "MEDIUM", "LONG")[i], p.range_hits[i]

    def missile_ranges(self, weapon_ref):
        """Pinned (short, medium, long) feet for read-only presentation.

        The same recorded row as missile_range(); no rule decision is made here.
        """
        row = self._equipment(weapon_ref)
        if not row.missile or row.ranges is None:
            raise UnsupportedRule("Equipment has no recorded missile ranges")
        return tuple(row.ranges)

    def validate_cover(self, penalty):
        p = self.equipment.parameters
        if type(penalty) is not int or not p.cover_min <= penalty <= p.cover_max:
            raise UnsupportedRule("Cover adjustment outside approved range")

    def is_thrown(self, alias):
        return self._equipment(alias).missile_type == "THROWN"

    def validate_encounter(self, actors, profile, dice):
        """Reject incomplete reference/loadout coverage before any die consumption."""
        from .rules_reference import resolve_wielded_weapon
        from .initiative import validate_shield
        self._check_profile(profile)
        # Existing scheduler and clock are still fixed algorithms. Do not claim
        # source-only switching of these policies is implemented.
        for rule, revision in (("HR-003", "v1.1"), ("HR-004", "v1.0")):
            try:
                self.profile.require(rule, revision)
            except CatalogueError as exc:
                raise UnsupportedRule("Active combat algorithm requires selected " + rule) from None
        acs = {}
        for actor in actors:
            for item in actor.equipped_items:
                self._equipment(item.item_ref)
            weapon = resolve_wielded_weapon(self, actor, profile)
            validate_shield(actor, weapon.hands_required, self)
            if dice.damage[actor.encounter_actor_id].sides != weapon.sides:
                raise UnsupportedRule("Selected damage die differs from pinned rules")
            self.strength_modifier(actor, "MELEE_TO_HIT")
            self.strength_modifier(actor, "MELEE_DAMAGE")
            if profile.missile_enabled:
                self.missile_modifier(actor)
            acs[actor.encounter_actor_id] = self.effective_ac(actor, profile)[0]
        for attacker in actors:
            for defender in actors:
                if attacker.side_id != defender.side_id:
                    self.attack_target(attacker, acs[defender.encounter_actor_id])

    def agent_weapon_context(self, actor, profile):
        """Only this actor's authored available gear, resolved from the same rules.

        Private combat-agent context, not a player projection or a SQL tool.
        """
        from .rules_reference import resolve_wielded_weapon
        from dataclasses import replace
        result = []
        for item in actor.equipped_items:
            row = self._equipment(item.item_ref)
            if row.category != "WEAPON":
                continue
            selected = replace(actor, wielded_weapon_ref=item.item_ref)
            try:
                weapon = resolve_wielded_weapon(self, selected, profile)
            except UnsupportedRule:
                continue
            result.append({"weapon_ref": weapon.weapon_id, "damage": f"1d{weapon.sides}",
                           "modes": weapon.attack_mode, "range_ft": row.ranges,
                           "hands_required": weapon.hands_required,
                           "source": weapon.rule_id, "revision": weapon.rule_version})
        return tuple(result)


def load_combat_rules_snapshot(query, *, record_date, profile_code, profile_revision,
                               class_level_record_date, chart_record_date, actors):
    """Trusted bootstrap; no query callback stored or available during combat."""
    from aidm.equipment_reference_repository import load_equipment_snapshot
    from aidm.combat_reference_repository import load_ability_hit_snapshot
    from aidm.hit_chart_repository import load_monster_hit_chart
    from aidm.rule_profiles import RuleProfileRepository
    if type(actors) is not tuple or not actors:
        raise UnsupportedRule("Explicit encounter roster required")
    aliases = tuple(sorted({i.item_ref for a in actors for i in a.equipped_items}))
    keys = tuple(sorted({_actor_class(a, class_level_record_date) for a in actors
                        if a.origin is not Origin.CREATURE}, key=lambda k: (k.character_class, k.level)))
    profile = RuleProfileRepository(query).load(profile_code, profile_revision)
    equipment = load_equipment_snapshot(query, record_date=record_date, aliases=aliases)
    ability = load_ability_hit_snapshot(query, record_date=record_date,
        operations=("MELEE_TO_HIT", "MELEE_DAMAGE", "MISSILE_TO_HIT", "ARMOR_CLASS"),
        class_levels=keys)
    chart = load_monster_hit_chart(query, record_date=chart_record_date)
    return CombatRulesSnapshot(equipment, ability, profile, chart, class_level_record_date)
