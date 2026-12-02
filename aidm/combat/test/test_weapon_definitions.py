"""DES-001.6.1: temporary versioned reference contract; no SQL or initiative changes."""
from dataclasses import replace

import pytest

from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import (
    FLAIL_RULE, PrototypeReferenceProvider, RuleProfile, UnsupportedRule,
    resolve_wielded_weapon,
)
from aidm.combat.state import EquipmentRef, FixtureError


@pytest.mark.parametrize("key,sides", [
    ("battleaxe", 8), ("polearm", 10), ("two-handed-sword", 10),
])
def test_two_handed_weapon_metadata_and_damage_modes(key, sides):
    provider = PrototypeReferenceProvider()
    rule = provider.weapon(key, RuleProfile())
    assert (rule.weapon_id, rule.sides, rule.hands_required, rule.shield_compatible) == (
        key, sides, 2, False)
    assert rule.attack_mode == "melee"
    assert rule.rule_version == "1983" and rule.origin == "BASE_RULES"
    assert "Mentzer" in rule.source_reference
    rule.validate_class("fighter")
    with pytest.raises(UnsupportedRule):
        rule.validate_class("halfling")
    standard = provider.weapon(key, RuleProfile(damage_mode="STANDARD_DAMAGE"))
    assert standard.sides == 6 and standard.rule_id == "BASIC83-WEAPON-STANDARD"
    assert standard.hands_required == 2 and not standard.shield_compatible


def test_flail_remains_damage_only_overlay():
    p = PrototypeReferenceProvider()
    with pytest.raises(UnsupportedRule, match="Flail requires"):
        p.weapon("flail", RuleProfile())
    rule = p.weapon("flail", RuleProfile(house_rule_overlays=(FLAIL_RULE,)))
    assert rule.sides == 8 and rule.rule_version == "1.1"
    assert rule.hands_required is None and rule.shield_compatible is None
    assert rule.permitted_classes is None and "damage only" in rule.source_reference
    with pytest.raises(UnsupportedRule):
        p.weapon("invented-weapon", RuleProfile())
    with pytest.raises(UnsupportedRule):
        RuleProfile(damage_mode="unapproved")


def test_explicit_wielded_ref_is_not_first_equipped_item():
    actor = canonical_three_vs_three().encounter.party.members[0]
    axe = EquipmentRef("battleaxe", "Battle axe", "test.owned")
    actor = replace(actor, equipped_items=(*actor.equipped_items, axe),
                    wielded_weapon_ref="battleaxe")
    assert actor.equipped_items[0].item_ref == "flail"
    assert resolve_wielded_weapon(PrototypeReferenceProvider(), actor, RuleProfile()).sides == 8
    with pytest.raises(FixtureError, match="Wielded weapon"):
        replace(actor, wielded_weapon_ref="polearm")


def test_unapproved_class_and_legacy_fixture():
    p = PrototypeReferenceProvider()
    party = canonical_three_vs_three().encounter.party.members
    sho = party[2]
    assert resolve_wielded_weapon(p, sho, RuleProfile()).weapon_id == "handaxe"
    axe = EquipmentRef("battleaxe", "Battle axe", "test.owned")
    sho = replace(sho, equipped_items=(*sho.equipped_items, axe),
                  wielded_weapon_ref="battleaxe")
    with pytest.raises(UnsupportedRule, match="class/size"):
        resolve_wielded_weapon(p, sho, RuleProfile())
