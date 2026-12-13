"""DES-001.3.1 stationary missile mechanics: Mentzer Basic PM pp.50,59-60.
Explicit fixture facts, not world inventory or geometry.
"""
from dataclasses import dataclass, replace
from types import MappingProxyType
from math import isfinite

from aidm.geometry import SpatialError
from aidm.computed_geometry import ComputedSpatialProvider
from .initiative import AttackIntent, validate_shield
from .rules_reference import UnsupportedRule, resolve_wielded_weapon, ModifierContribution
from .state import Origin

RANGES = MappingProxyType({
    "shortbow": (50, 100, 150), "longbow": (70, 140, 210),
    "crossbow": (60, 120, 180), "dagger": (10, 20, 30),
})
SOURCE = "BASIC83-PM59-60-MISSILE"


@dataclass(frozen=True, slots=True)
class CoverFact:
    attacker: str
    target: str
    penalty: int
    blocked: bool = False
    target_immobile: bool = False

    def __post_init__(self):
        if (not self.attacker or not self.target or self.attacker == self.target
                or type(self.penalty) is not int or not -4 <= self.penalty <= 0
                or type(self.blocked) is not bool or type(self.target_immobile) is not bool):
            raise UnsupportedRule("Invalid authored cover fact")


@dataclass(frozen=True, slots=True)
class MissileScene:
    ammunition: tuple[tuple[str, str, int], ...]
    cover: tuple[CoverFact, ...]
    source_ref: str = "SYNTHETIC_MISSILE_FIXTURE"

    def __post_init__(self):
        if (not isinstance(self.ammunition, tuple) or not isinstance(self.cover, tuple)
                or not isinstance(self.source_ref, str) or not self.source_ref.strip()):
            raise UnsupportedRule("Typed missile scene required")
        keys = []
        for row in self.ammunition:
            if (not isinstance(row, tuple) or len(row) != 3
                    or not isinstance(row[0], str) or not row[0]
                    or row[1] not in RANGES or type(row[2]) is not int or row[2] < 0):
                raise UnsupportedRule("Invalid mock ammunition row")
            keys.append(row[:2])
        if len(set(keys)) != len(keys) or any(not isinstance(c, CoverFact) for c in self.cover):
            raise UnsupportedRule("Duplicate ammunition or invalid cover")
        if len({(c.attacker, c.target) for c in self.cover}) != len(self.cover):
            raise UnsupportedRule("Duplicate cover fact")


def declared_actor(actor, weapon_ref):
    if not isinstance(weapon_ref, str) or sum(i.item_ref == weapon_ref for i in actor.equipped_items) != 1:
        raise UnsupportedRule("Declared weapon not available in fixture equipment")
    return replace(actor, wielded_weapon_ref=weapon_ref)


def missile_intent(provider, actor, profile, weapon_ref, *, inherent_delay_source=None):
    weapon = resolve_wielded_weapon(provider, declared_actor(actor, weapon_ref), profile)
    if weapon.attack_mode not in ("missile", "both") or (
            not callable(getattr(provider, "missile_range", None)) and weapon.weapon_id not in RANGES):
        raise UnsupportedRule("Unsupported missile weapon")
    validate_shield(actor, weapon.hands_required, provider)
    dexterity(actor, provider)
    return AttackIntent(actor.encounter_actor_id, actor.side_id, "ATTACK_MISSILE",
                        weapon.weapon_id, weapon.hands_required, inherent_delay_source)


def dexterity(actor, provider=None):
    if callable(getattr(provider, "missile_modifier", None)):
        return provider.missile_modifier(actor)
    # Legacy synthetic reference path only.
    if actor.origin is Origin.CREATURE:
        return ModifierContribution(actor.source_ref, "MISSILE_TO_HIT", 0, "MONSTER_NO_CHARACTER_DEX")
    values = {a.name: a.source_value for a in actor.ability_scores}
    overrides = {a.field_name: a.scenario_value for a in actor.scenario_overrides}
    dex = overrides.get("DEX", values.get("DEX"))
    if type(dex) is not int or not 3 <= dex <= 18:
        raise UnsupportedRule("Missing verified Dexterity")
    amount = -3 if dex == 3 else -2 if dex <= 5 else -1 if dex <= 8 else 0 if dex <= 12 else 1 if dex <= 15 else 2 if dex <= 17 else 3
    return ModifierContribution("SCENARIO_OVERRIDE" if "DEX" in overrides else actor.source_ref,
                                "MISSILE_TO_HIT", amount, "BASIC83-PM50-DEX")


def range_band(weapon_ref, distance):
    if weapon_ref not in RANGES or type(distance) not in (int, float) or not isfinite(distance) or distance < 0:
        raise UnsupportedRule("Invalid missile range fact")
    short, medium, long = RANGES[weapon_ref]
    if distance > long:
        raise UnsupportedRule("Missile target outside range")
    return ("SHORT", 1) if distance <= short else ("MEDIUM", 0) if distance <= medium else ("LONG", -1)


def shot_facts(scene, graph, actor_id, target_id, weapon_ref, provider=None, *,
               target_immobile=None, profile_ref=None):
    # Computed shots consume the same ordered geometry receipt, not stale
    # legacy scene.cover rows. A trusted current actor-state mobility fact
    # and pinned profile are mandatory; no inference from stationary scene.
    computed = isinstance(graph, ComputedSpatialProvider)
    try:
        fact = (graph.get_facts(actor_id, target_id) if computed else
                graph.get_relation(actor_id, target_id))
    except SpatialError:
        raise UnsupportedRule("Missing spatial relation") from None
    if computed:
        if (not graph.matches_profile(profile_ref) or type(target_immobile) is not bool
                or fact.has_line_of_sight is not True
                or fact.cover_classification not in ("NONE", "PARTIAL")
                or fact.cover_penalty is None):
            raise UnsupportedRule("Unverified computed missile context")
        cover = CoverFact(actor_id, target_id, fact.cover_penalty,
                          target_immobile=target_immobile)
    else:
        cover = next((c for c in scene.cover if (c.attacker, c.target) == (actor_id, target_id)), None)
    if cover is None or cover.blocked or not fact.has_line_of_sight:
        raise UnsupportedRule("Unknown or blocked missile line of sight/cover")
    if callable(getattr(provider, "missile_range", None)):
        provider.validate_cover(cover.penalty)
        band, modifier = provider.missile_range(weapon_ref, fact.distance_ft,
                                                 target_immobile=cover.target_immobile)
        return fact, cover, band, modifier
    # Legacy synthetic reference path only.
    if fact.distance_ft < 5 and (weapon_ref == "dagger" or not cover.target_immobile):
        raise UnsupportedRule("Target too close for this missile action")
    band, modifier = range_band(weapon_ref, fact.distance_ft)
    return fact, cover, band, modifier
