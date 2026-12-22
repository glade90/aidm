"""DES-001.2 bounded prototype reference provider (TD-AIDM-DATA-001).

Only source-backed low-level melee inputs needed by the owner 3v3 scenario are
represented. Not a transcribed rules table, full ruleset, or persistent DB.
Swap ReferenceProvider for a governed repository in a later Story.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from .state import Combatant, Origin
from .hit_chart import HitChartError, MonsterHitChart, synthetic_hit_chart

FLAIL_RULE = "HR-WEAPON-FLAIL-001"
BASE_RULES = "mentzer-basic-1983"


class UnsupportedRule(ValueError):
    """Necessary game rule, equipment fact or verified profile is unavailable."""


@dataclass(frozen=True, slots=True)
class WeaponRule:
    weapon_id: str
    sides: int
    rule_id: str
    rule_version: str
    origin: str
    # Temporary fixture metadata only; None means the property is not approved.
    hands_required: int | None = None
    shield_compatible: bool | None = None
    permitted_classes: tuple[str, ...] | None = None
    attack_mode: str = "melee"
    source_reference: str = "Mentzer Basic Players Manual, pp. 58–61"

    def validate_class(self, class_id: str) -> None:
        if self.permitted_classes is not None and class_id not in self.permitted_classes:
            raise UnsupportedRule("Weapon not approved for character class/size in this profile")


@dataclass(frozen=True, slots=True)
class ModifierContribution:
    source_id: str
    operation: str
    amount: int
    rule_id: str


@dataclass(frozen=True, slots=True)
class RuleProfile:
    """A versioned MELEE fixture subset, not full Mentzer-compliant combat."""

    profile_id: str = "prototype.mentzer-basic-1983.melee.v1"
    base_rules: str = BASE_RULES
    house_rule_overlays: tuple[str, ...] = ()
    morale_enabled: bool = False
    missile_enabled: bool = False
    magic_enabled: bool = False
    stationary_fixture: bool = True
    # Provisional equipment is used only when the owner explicitly authorises
    # the fixture loadout, never as a correction to persistent character data.
    fixture_loadout_confirmed: bool = False
    damage_mode: str = "VARIABLE_DAMAGE"

    def __post_init__(self) -> None:
        if self.base_rules != BASE_RULES or not self.profile_id or self.profile_id.startswith(" "):
            raise UnsupportedRule("Unsupported rules profile")
        if self.damage_mode not in ("VARIABLE_DAMAGE", "STANDARD_DAMAGE"):
            raise UnsupportedRule("Unsupported weapon damage mode")
        if len(self.house_rule_overlays) != len(set(self.house_rule_overlays)):
            raise UnsupportedRule("Duplicate house-rule overlay")
        if any(type(v) is not bool for v in (self.morale_enabled, self.missile_enabled,
                                             self.magic_enabled, self.stationary_fixture,
                                             self.fixture_loadout_confirmed)):
            raise UnsupportedRule("Invalid rule flag")


class ReferenceProvider(Protocol):
    def weapon(self, weapon_id: str, profile: RuleProfile) -> WeaponRule: ...
    def attack_target(self, actor: Combatant, defender_ac: int) -> tuple[int, str]: ...
    def effective_ac(self, defender: Combatant, profile: RuleProfile) -> tuple[int, tuple[ModifierContribution, ...]]: ...
    def strength_modifier(self, actor: Combatant, operation: str) -> ModifierContribution: ...


def effective_ability_score(actor: Combatant, ability: str) -> tuple[int, str]:
    """Resolve the imported ability and authorised override once for rules and reads.

    Missing or out-of-domain values are unknown, never a guessed neutral score.
    The origin reference is internal; public projections expose only the score.
    """
    if actor.origin is Origin.CREATURE:
        raise UnsupportedRule("Creature has no player-character ability score")
    values = {x.name: x.source_value for x in actor.ability_scores}
    overrides = {x.field_name: x.scenario_value for x in actor.scenario_overrides}
    value = overrides.get(ability, values.get(ability))
    if type(value) is not int or not 3 <= value <= 18:
        raise UnsupportedRule("Unverified or missing ability value")
    return value, ("SCENARIO_OVERRIDE" if ability in overrides else actor.source_ref)


def class_level_parts(class_level_ref: str | None) -> tuple[str, str, int]:
    """(race, class, level) from a class_level_ref such as "human.fighter.1" or "halfling.1".

    The one parser of this convention, used once for rules and reads: the rules
    snapshot builds its class-level key from it and the read-only GeoViewer
    (DES-018.2.2) shows the same race, class and level. A demi-human reference
    names the race-class twice (Halfling, Halfling). Anything else is rejected
    with the messages the rules snapshot has always given, never guessed.
    """
    parts = (class_level_ref or "").split(".")
    if len(parts) not in (2, 3) or (len(parts) == 3 and parts[0] != "human"):
        raise UnsupportedRule("Missing supported class-level identity")
    try:
        if not parts[-1].isdigit():
            raise ValueError()
        return parts[0].title(), parts[-2].title(), int(parts[-1])
    except ValueError:
        raise UnsupportedRule("Unsupported class-level identity") from None


def resolve_wielded_weapon(provider: ReferenceProvider, actor: Combatant,
                           profile: RuleProfile) -> WeaponRule:
    weapon_ref = actor.selected_weapon_ref
    if weapon_ref is None:
        raise UnsupportedRule("No equipped weapon")
    rule = provider.weapon(weapon_ref, profile)
    if rule.weapon_id != weapon_ref:
        raise UnsupportedRule("Weapon definition identity mismatch")
    # Monster equipment is governed by the encounter's authored definition.
    # Legacy source-approved flail overlay supplies damage only.
    if actor.origin is not Origin.CREATURE and rule.permitted_classes is not None:
        parts = (actor.class_level_ref or "").split(".")
        class_id = parts[-2] if len(parts) >= 2 else ""
        rule.validate_class(class_id)
    return rule


class PrototypeReferenceProvider:
    """Monster attacks use a complete immutable chart selected at bootstrap.
    The default is explicitly TEST_ONLY for the existing synthetic harness.
    Character, weapon and modifier rules are unchanged.
    """

    _weapons = {
        "longsword": WeaponRule("longsword", 8, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                               1, True, ("fighter", "elf", "dwarf", "thief")),
        "handaxe": WeaponRule("handaxe", 6, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                             1, True, ("fighter", "elf", "dwarf", "halfling", "thief")),
        "shortsword": WeaponRule("shortsword", 6, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                                1, True, ("fighter", "elf", "dwarf", "halfling", "thief")),
        # Only the explicitly bounded prototype class combinations are approved
        # here; other class/size cases need a source-backed extension.
        "battleaxe": WeaponRule("battleaxe", 8, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                               2, False, ("fighter", "elf")),
        "polearm": WeaponRule("polearm", 10, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                             2, False, ("fighter", "elf")),
        "two-handed-sword": WeaponRule("two-handed-sword", 10, "BASIC83-WEAPON-VARIABLE", "1983", "BASE_RULES",
                                      2, False, ("fighter", "elf")),
    }
    _supported_classes = frozenset(("human.fighter.1", "halfling.1", "human.magic-user.1"))
    _weapons.update({
        "shortbow": WeaponRule("shortbow", 6, "BASIC83-PM60-ARROW", "1983", "BASE_RULES",
                               2, False, ("fighter", "elf", "dwarf", "halfling", "thief"), "missile"),
        "longbow": WeaponRule("longbow", 6, "BASIC83-PM60-ARROW", "1983", "BASE_RULES",
                              2, False, ("fighter", "elf"), "missile"),
        "crossbow": WeaponRule("crossbow", 6, "BASIC83-PM60-QUARREL", "1983", "BASE_RULES",
                               2, False, ("fighter", "elf", "dwarf", "thief"), "missile"),
        "dagger": WeaponRule("dagger", 4, "BASIC83-PM60-DAGGER", "1983", "BASE_RULES",
                             1, True, ("fighter", "elf", "dwarf", "halfling", "thief", "magic-user"), "both"),
    })
    def __init__(self, hit_chart: MonsterHitChart | None = None):
        if hit_chart is not None and not isinstance(hit_chart, MonsterHitChart):
            raise UnsupportedRule("Invalid monster attack reference")
        self.hit_chart = hit_chart if hit_chart is not None else synthetic_hit_chart()

    def weapon(self, weapon_id: str, profile: RuleProfile) -> WeaponRule:
        if weapon_id == "flail":
            if FLAIL_RULE not in profile.house_rule_overlays:
                raise UnsupportedRule("Flail requires approved HR-WEAPON-FLAIL-001 overlay")
            # HR-002: owner-approved 1d8 damage only, from the 5e 2014/2024
            # equipment table. No other 5e properties are imported.
            return WeaponRule("flail", 8, FLAIL_RULE, "1.1", "OWNER_APPROVED_HOUSE_RULE",
                              source_reference="HR-002; D&D 5e 2014/2024 equipment table, damage only")
        try:
            rule = self._weapons[weapon_id]
            if profile.damage_mode == "STANDARD_DAMAGE":
                return replace(rule, sides=6, rule_id="BASIC83-WEAPON-STANDARD")
            return rule
        except KeyError:
            raise UnsupportedRule("Weapon profile not implemented") from None

    def strength_modifier(self, actor: Combatant, operation: str) -> ModifierContribution:
        if operation not in ("MELEE_TO_HIT", "MELEE_DAMAGE"):
            raise UnsupportedRule("Unsupported ability modifier operation")
        if actor.origin is Origin.CREATURE:
            return ModifierContribution(actor.source_ref, operation, 0, "MONSTER_NO_CHARACTER_STR")
        strength, source = effective_ability_score(actor, "STR")
        # 1983 Basic ability adjustment reference. First-slice only.
        amount = -3 if strength == 3 else -2 if strength <= 5 else -1 if strength <= 8 else 0 if strength <= 12 else 1 if strength <= 15 else 2 if strength <= 17 else 3
        return ModifierContribution(source, operation, amount, "BASIC83-STR-MELEE")

    def effective_ac(self, defender: Combatant, profile: RuleProfile) -> tuple[int, tuple[ModifierContribution, ...]]:
        if defender.armor_class_source is not None:
            return defender.armor_class_source, (ModifierContribution(defender.source_ref, "ARMOR_CLASS", 0, "OWNER_SOURCE_AC"),)
        items = {x.item_ref: x for x in defender.equipped_items}
        if "plate" not in items or not profile.fixture_loadout_confirmed:
            raise UnsupportedRule("Effective defender AC requires verified or fixture-authorised loadout")
        shield_ids = {"ordinary-shield", "plus-one-shield"}.intersection(items)
        if len(shield_ids) > 1:
            raise UnsupportedRule("Ambiguous mutually-exclusive equipped shields")
        entries = [ModifierContribution("plate", "ARMOR_CLASS", 3, "BASIC83-PLATE-BASE-AC")]
        if "ordinary-shield" in shield_ids:
            entries.append(ModifierContribution("ordinary-shield", "ARMOR_CLASS", -1, "BASIC83-SHIELD"))
        if "plus-one-shield" in shield_ids:
            entries.append(ModifierContribution("plus-one-shield", "ARMOR_CLASS", -1, "BASIC83-SHIELD"))
            entries.append(ModifierContribution("plus-one-shield:enchanted", "ARMOR_CLASS", -1, "OWNER-MAGIC-SHIELD-PLUS-ONE"))
        ac = sum(x.amount for x in entries)
        return ac, tuple(entries)

    def supports_monster_hit_dice(self, hit_dice: str | None) -> bool:
        """Actual selected chart capability; encounter data supplies the HD."""
        return self.hit_chart.supports(hit_dice)

    def attack_target(self, actor: Combatant, defender_ac: int) -> tuple[int, str]:
        if actor.origin is Origin.CREATURE:
            try:
                return self.hit_chart.lookup(actor.monster_hd_ref, defender_ac)
            except HitChartError as exc:
                raise UnsupportedRule(str(exc)) from None
        if type(defender_ac) is not int or not 0 <= defender_ac <= 9:
            raise UnsupportedRule("This source-verified character slice supports defender AC 0..9 only")
        if actor.class_level_ref in self._supported_classes:
            rule_id = "BASIC83-CHARACTER-LEVEL1-ATTACK"
            base_at_ac9 = 11
        else:
            raise UnsupportedRule("Unsupported character class/level attack band")
        return base_at_ac9 + (9 - defender_ac), rule_id